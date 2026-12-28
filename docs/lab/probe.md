# Debug probe

Flash and debug a real microcontroller over JTAG or SWD, from inside the Lab.

| | |
|---|---|
| **Open it** | the **Debug probe** button of the activity bar (no keyboard shortcut) |
| **Needs** | the `externals/openocd` submodule, the GUI's build (the Lab makes it itself at the first start; Node 20 or newer), an `openocd` program, and a debug probe on USB for real work |
| **Works on** | the chip on your probe: its flash, memory and registers. It reads firmware images and SVD files that you name. It does not change your Lab project |

![OpenOCD Studio in the Debug probe workspace, opened from a catalog target](../images/lab-probe.png)

This tab is a frame around another program: OpenOCD Studio, the browser GUI of [OpenOCD](../tools/openocd.md). The
Lab starts it as a child process and stops it when the Lab stops. The studio's pages are described on the tool
page. This page is about what the Lab adds around it.

## When to use it

- The firmware runs on the emulated board and you now want it on the real one.
- You want to halt the real processor and read memory, registers or peripherals.
- A Cortex-M stopped in a fault handler and you want to know why.

!!! warning "Real hardware"
    Halting a processor leaves motors and power stages in their last state. A reset before reading clears the fault
    registers.

## Your first five minutes

You can do steps 1 to 4 without a probe.

1. Open the Lab and click **Debug probe**. The pill says `running`. If it says `stopped`, press **▶ Start**. If the
   **▶ Start** button is off, press **Setup**: the side panel says what is missing (the GUI build, Node or the tool).
2. Look at the toolbar: the text after the version names the tool this GUI drives.
3. Now let the Lab choose the chip for you. Go to [Catalog](catalog.md) and filter by kind `mcu`.
4. Select a target. A target that OpenOCD has a script for has the button **Open in OpenOCD Studio**. Press it. The
   studio opens on Session Setup with that target chosen.
5. With a probe plugged in, pick it in the studio and launch the session. From here the work is the studio's: see
   [A guided first session](../tools/openocd.md#a-guided-first-session).

## What is on the screen

| Control | What it does |
|---|---|
| the pill and version | whether the studio runs, and which version it is |
| **Setup** | shows or hides the setup panel: source, Node, the tool, and the process output |
| **Check again** | looks for the GUI build, Node and the tool again |
| **▶ Start**, **■ Stop** | start and stop OpenOCD Studio |
| **⟳** | reloads its page |
| **⧉ Window** | opens it in a browser window of its own |

Every path field inside the studio has a **Browse…** button. It lists the folders of this computer, so the path is
one OpenOCD can open.

## The pages, with pictures

The pictures were taken without a connected target; that is what you see before **Connect**. The buttons turn on
when a target answers.

**Session Setup** finds the probes on USB and offers the configuration that fits each. Choose a probe and a
target, look at the command, then **Launch OpenOCD**.

![Session Setup with three probes found](../images/lab/probe-session-setup.png)

**Memory** reads and writes memory, loads an image, compares it, or saves a part of the memory to a file. The
dump is what [Firmware RE](firmware.md) takes.

![The Memory page](../images/lab/probe-memory.png)

**Flash** lists the flash banks, programs and verifies a file, erases sectors and changes the protection. Red
buttons erase.

![The Flash page](../images/lab/probe-flash.png)

**Debug** has the run control, breakpoints, watchpoints, the speed of the adapter and the ports for GDB.

![The Debug page](../images/lab/probe-debug.png)

**Crash** halts a Cortex-M (or takes one that stands in its fault handler), reads the fault registers and the
saved registers, and explains them. It writes nothing. Its text goes into **Paste a report…** in
[Logs](logs.md), which adds the function and the source line.

![The Crash page](../images/lab/probe-crash.png)

**RTT & Trace** gets text out of the chip without a serial port: SEGGER RTT, semihosting, SWO and ITM.

![The RTT and trace page](../images/lab/probe-rtt-trace.png)

**Peripherals** loads the chip's SVD file and shows each register by name, field by field.

![The Peripherals page](../images/lab/probe-peripherals.png)

## How it connects to the rest

- **From the catalog.** The [Catalog](catalog.md) holds the programming targets of the OpenOCD submodule.
  **Open in OpenOCD Studio** starts the studio with one chosen.
- **Beside emulation.** [Emulation](emulation.md) starts OpenOCD for debug launches of sessions. This tab is the
  full control surface for the same tool.
- **To the bench.** After flashing, measure the real board in [Bench](bench.md) and compare it with the emulated
  run.
- **Without the GUI.** `GET /api/probe`, `POST /api/probe/start` (with an optional `{choice: {...}}` of `target`,
  `interface`, `board`, `page`) and `POST /api/probe/stop`.

## Go deeper

- [Debug probe and FPGA loader workspaces](../reference/lab.md#debug-probe-and-fpga-loader-workspaces) in the Lab
  reference: variables, API, the catalog of targets, the **Crash** page.
- [OpenOCD](../tools/openocd.md): the fork, how to build it, and [OpenOCD Studio](../tools/openocd.md#openocd-studio).
- Guide: [Debug firmware with cortex-debug](../guides/debug-firmware-cortex-debug.md).
- Tutorial: [From pinout to debugger (MSPM0C1104)](../tutorials/mspm0c1104-pinout-debug.md).
