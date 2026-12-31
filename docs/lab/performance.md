# Performance

See what your firmware does while it runs: which files and functions the chip spends its instructions on, what never
runs, who calls whom, and what happens when: main program, tasks, interrupts and sleep. It works with bare metal, with an
Arduino sketch and with an RTOS, in the emulation and on a real chip.

| | |
|---|---|
| **Open it** | the button with the divided square in the **RUN** group of the activity bar |
| **Needs** | firmware that runs in Renode, or a Cortex-M chip behind a debug probe. An ELF file built with `-g` gives functions, files and lines; without `-g` there are only functions |
| **Works on** | runs of the open project, running Renode and OpenOCD sessions of [Emulation](emulation.md), and real chips |

![The Performance tab](../images/lab-performance.png)

## When to use it

- You have a codebase in front of you that you do not know, and want to see which part of it is alive.
- The firmware is too slow, or the core never sleeps, and you want to know where the instructions go.
- You want to know which code your test scenario has not reached.
- You want to know how regular the main loop is, how long an interrupt takes, or which task runs when.
- You changed something and want to see what became faster and what slower.

## Your first five minutes

1. Open the example `rc-servo-l476` and the **Performance** tab.
2. Press **Run and measure**. The project runs as with **Run**, and the map fills while it runs.
3. Read the map. A frame is a folder or a file, a rectangle is a function. It is as large as its code, and the brighter
   (in the light theme: darker) the more instructions ran in it. Hatched functions never ran.
4. Click a function. Beside the map you see who enters it, which functions it enters, and its source with the
   instructions of every line. Click a caller to go there.
5. Click the name of a folder or file to see it alone. **All code** goes back.
6. Set **Size** to *instructions*: now the area is the cost, and what never ran is gone.
7. Open **Timeline**, turn the wheel over it to zoom in, and drag it. Below the rows of tasks and interrupts you see
   the functions that ran at that moment.

To measure a session of the [Emulation](emulation.md) tab, choose it in the first list and press **Measure this
session**. It counts from that moment on.

## The views

| View | What it shows |
|---|---|
| **Map** | all code: how large, how busy, what never ran |
| **Flame graph** | who called whom. The width is the instructions of a function with all that it calls. There is a part for each task and one for the interrupts. Click a bar to see it alone |
| **Timeline** | a row for the main program or each task, for each interrupt, and for sleep. Wheel: zoom. Drag: move. Click: set a mark, then the pointer tells the time from it |
| **Timing** | how regularly the main loop, the interrupts and the functions come (shortest, mean, longest period) and the longest run, from the entry to the return. Below it the deepest stack that the calls so far needed |
| **Call graph** | the functions around the chosen one: callers to the left, called ones to the right. Click one to go there |
| **Memory** | which function reads and writes which variable and which register. It is counted only when you ask for it, because it makes busy firmware some 1.6 times slower again |

![The timeline of a firmware with FreeRTOS: a row for each task, each interrupt and sleep](../images/lab-performance-timeline.png)

A main loop is found by itself: the loop that still goes round, or `loop()` of an Arduino sketch.

Tasks are told apart for FreeRTOS, ThreadX, Zephyr and µC/OS by the variable that points to the current task. Their names
come from the debug information. FreeRTOS and Zephyr have been tried.

## A real chip

1. Press **Real chip…** and choose the ST-LINK, an OpenOCD configuration of yours, or the Tcl port of an OpenOCD that
   runs already.
2. Give the ELF file of the program that is on the chip. The Lab compares it with the flash and refuses another build.
   Without a file you get addresses only.
3. Press **Record**. **Stop recording** ends it and puts the trace registers back.

The chip goes on running: it is not flashed, reset or halted. There are two ways, and the Lab says beside the buttons which one it uses:

| | With the SWO pin wired to the probe | Without |
|---|---|---|
| **Cores** | Cortex-M3, M4, M7 | every Cortex-M whose debug unit has a program counter register to sample |
| **You get** | every entry and exit of an interrupt with its time, switches of tasks, sleep, and up to 5000 samples of the program counter a second | about 1000 samples a second |
| **You do not get** | who called whom, accesses to memory | those, and no times |

This was tried on one STM32L476 with an ST-LINK: samples and times of interrupts. Switches of tasks and sleep on a real
chip were tested with made-up packets only.

On the usual Nucleo boards SWO is wired. A program that uses the pin for something else (PB3 on many STM32) cannot be
recorded that way. An OpenOCD session of the [Emulation](emulation.md) tab is in the first list: press **Measure this
session**.

## What is on the screen

| Control | What it does |
|---|---|
| first list | the run or session that is shown. The last few measured runs stay until the Lab is closed |
| second list | the processor core, on a chip with several |
| **Run and measure** | runs the project and counts |
| **Count anew** | forgets the counts of a running emulation, for example those of the start-up |
| **Real chip…**, **Stop recording** | see above |
| **Keep a copy** | keeps these numbers until the Lab is closed, and compares with them |
| **Compare with** | another run or a kept copy. The map shows what became more (orange) and less (blue), and the table gets a column. Functions are matched by file and name, so two builds can be compared |
| **Export** | files for other tools: stacks for flame graph tools, callgrind for KCachegrind, coverage as LCOV, a table (CSV), a trace for Perfetto |
| **every run** | also counts in runs that are started with **Run** or ++f5++ |
| **Colour** | *instructions*; *instructions per entry* finds expensive functions; *times entered* finds the ones called most; *part of its code that ran* shows gaps in a test; *cycles*; *stack of one call*; *changes in git, one year* shows whether the busy code is also the one that changes often |
| **Size** | *code size* or *instructions* |
| **Find** | dims everything else in the map, and filters the table |
| **Load over time** | the part of the simulated time in which the core did not sleep |
| the table | the same numbers; click a heading to sort |

## What the numbers mean

In the emulation:

- **They are counts, not samples.** Renode reports every block of code that it executes, so also a function that ran
  once is there, and the sum is the exact number of instructions.
- **They are instructions, not time.** Renode has no pipeline, caches or flash wait states. Every instruction takes the
  same time there, so sleep and the periods of timers are right, and the length of a piece of code is only as good as
  that. Measure it on the real chip, or on the [Bench](bench.md), when it matters.
- **Cycles** are a range for a Cortex-M: the least and the most by Arm's published instruction timings, for a memory
  without wait states. A Cortex-M7 is only roughly right. They were not compared with a real chip. For an ATmega the
  emulated core counts the cycles itself, so there is one number. For other cores there is none.
- **The load** assumes the speed that the Renode platform gives the core (often 100 million instructions per second),
  which may not be the clock that your firmware sets.
- **A function's instructions are its own**, without those of the functions it calls. A function that the compiler built
  into another one is counted in that one; its source lines still show their own counts.
- **Entered** counts calls, jumps from other functions, and interrupts. A function that calls itself is not counted again.
- **The stack** is that of the calls which really happened, not the worst case.
- A loop that waits is hot too: the core executes it. If `main` is the hottest function of a firmware without a sleep
  instruction, that is what you see.

On a real chip:

- **They are samples.** A function with twice the samples took about twice the time. One that runs briefly may be missing,
  so *not seen* is not *never ran*.
- **The load** is the part of the samples in which the core did not sleep.
- Times of interrupts are the chip's own, in clock cycles. **The chip dropped packets** means that more happened than SWO
  can carry: some interrupts are missing then.

## Limits

- Only cores that Renode translates can be counted (Arm, RISC-V, Xtensa and others). A core with its own simulator, such
  as the MSP430X, is named as not countable.
- Lines and the part that ran need the lengths of the instructions, which the Lab knows for Cortex-M, RISC-V, AVR, Xtensa and
  instruction sets with a fixed length of 4 bytes. On others a block of code counts for its first line.
- For a `.hex` or `.bin` file the names come from an `.elf`, `.out` or `.axf` file of the same name beside it. That
  includes an image for the serial flash of an ESP32.
- Runs with **mock hardware** execute no firmware, so there is nothing to measure.
- The timeline keeps the latest 30,000 changes between tasks, interrupts and sleep, and the latest 60,000 calls and
  returns. In firmware that never sleeps those are the last tenths of a second.
- Compilers turn a call at the end of a function into a jump. The tree shows it as a call, so the function that jumped
  stays there, and its longest run includes the other one.
- Counting makes the emulation slower: about twice as slow for firmware that never sleeps, hardly at all for firmware
  that sleeps most of the time. Each measured run also starts some seconds later. The simulated time and the results stay the same.

## How it connects to the rest

- The state machines of the firmware, live: [States](states.md).
- What the firmware prints and its variables: [Monitor](monitor.md).
- An image without its source: [Firmware RE](firmware.md).
