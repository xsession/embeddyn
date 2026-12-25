# Performance

See your firmware as a map: which files and functions the chip spends its instructions on, what never runs, and who
calls whom.

| | |
|---|---|
| **Open it** | the button with the divided square in the **RUN** group of the activity bar |
| **Needs** | firmware that runs in Renode. An ELF file built with `-g` gives functions, files and lines; without `-g` there are only functions |
| **Works on** | runs of the open project, and running Renode sessions of [Emulation](emulation.md) |

![The Performance tab](../images/lab-performance.png)

## When to use it

- You have a codebase in front of you that you do not know, and want to see which part of it is alive.
- The firmware is too slow, or the core never sleeps, and you want to know where the instructions go.
- You want to know which code your test scenario has not reached.

## Your first five minutes

1. Open the example `rc-servo-l476` and the **Performance** tab.
2. Press **Run and measure**. The project runs as with **Run**, and the map fills while it runs.
3. Read the map. A frame is a folder or a file, a rectangle is a function. It is as large as its code, and the brighter
   (in the light theme: darker) the more instructions ran in it. Hatched functions never ran.
4. Click a function. Beside the map you see who enters it, which functions it enters, and its source with the
   instructions of every line. Click a caller to go there.
5. Click the name of a folder or file to see it alone. **All code** goes back.
6. Set **Size** to *instructions*: now the area is the cost, and what never ran is gone.

To measure a session of the [Emulation](emulation.md) tab, choose it in the first list and press **Measure this
session**. It counts from that moment on.

## What is on the screen

| Control | What it does |
|---|---|
| first list | the run or session that is shown. The last few measured runs stay until the Lab is closed |
| second list | the processor core, on a chip with several |
| **Run and measure** | runs the project and counts |
| **Count anew** | forgets the counts of a running emulation, for example those of the start-up |
| **every run** | also counts in runs that are started with **Run** or ++f5++ |
| **Colour** | *instructions*; *instructions per entry* finds expensive functions; *times entered* finds the ones called most; *part of its code that ran* shows gaps in a test |
| **Size** | *code size* or *instructions* |
| **Find** | dims everything else in the map, and filters the table |
| **Load over time** | the part of the simulated time in which the core did not sleep |
| the table | the same numbers; click a heading to sort |

## What the numbers mean

- **They are counts, not samples.** Renode reports every block of code that it executes, so also a function that ran
  once is there, and the sum is the exact number of instructions.
- **They are instructions, not cycles.** Renode has no pipeline, caches or flash wait states. A division counts as much
  as an addition. Use the numbers to compare parts of the code and to find what is worth a look, then measure the time
  on the real chip, for example on the [Bench](bench.md).
- **The load** assumes the speed that the Renode platform gives the core (often 100 million instructions per second),
  which may not be the clock that your firmware sets.
- **A function's instructions are its own**, without those of the functions it calls. A function that the compiler built
  into another one is counted in that one; its source lines still show their own counts.
- **Entered** counts calls, jumps from other functions, and interrupts. A function that calls itself is not counted again.
- A loop that waits is hot too: the core executes it. If `main` is the hottest function of a firmware without a sleep
  instruction, that is what you see.

## Limits

- Only cores that Renode translates can be counted (Arm, RISC-V, Xtensa and others). A core with its own simulator, such
  as the MSP430X, is named as not countable.
- Lines and the part that ran need the lengths of the instructions, which the Lab knows for Cortex-M, RISC-V and
  instruction sets with a fixed length of 4 bytes. On others a block of code counts for its first line.
- For a `.hex` or `.bin` file the names come from an `.elf`, `.out` or `.axf` file of the same name beside it.
- Runs with **mock hardware** execute no firmware, so there is nothing to measure.
- Counting makes the emulation slower: about twice as slow for firmware that never sleeps, hardly at all for firmware
  that sleeps most of the time. Each measured run also starts some seconds later. The simulated time and the results stay the same.

## How it connects to the rest

- The state machines of the firmware, live: [States](states.md).
- What the firmware prints and its variables: [Monitor](monitor.md).
- An image without its source: [Firmware RE](firmware.md).
