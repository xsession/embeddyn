# FPGA loader

Program a real FPGA, or its flash, with the bitstream you built.

| | |
|---|---|
| **Open it** | the **FPGA loader** button of the activity bar (no keyboard shortcut) |
| **Needs** | the `externals/openFPGALoader` submodule, the GUI's build (the Lab makes it itself at the first start; Node 20 or newer), an `openFPGALoader` program, and a programmer on USB for real work |
| **Works on** | the FPGA on your programmer and the bitstream file you name. Uploaded images and the GUI's settings go to `~/.local/share/embeddyn/openfpgaloader`. It does not change your Lab project |

![The openFPGALoader Control Center in the FPGA loader workspace](../images/lab-loader.png)

This tab is a frame around another program: the Control Center, the browser GUI of
[openFPGALoader](../tools/openfpgaloader.md). The Lab starts it as a child process and stops it when the Lab
stops. Its pages are described on the tool page. This page is about what the Lab adds around it.

## When to use it

- The HDL design is built and you want it on the real FPGA.
- You want to know which FPGA is in the JTAG chain of a board.
- A board does not start after programming and you want to know why.

## Your first five minutes

You can do steps 1 to 3 without a programmer.

1. Open the Lab and click **FPGA loader**. The pill says `running`. If it says `stopped`, press **▶ Start**. If
   **▶ Start** is off, press **Setup**: the side panel says what is missing.
2. Go to [Catalog](catalog.md) and filter by kind `fpga`. Select an FPGA and press **Open in FPGA loader**.
3. You are back in this tab, and the part is filled in. The part is the family name: add the package before you
   write flash.
4. With a programmer plugged in, follow the three steps of the Control Center's page: programmer, bitstream,
   operation. See [The Program page](../tools/openfpgaloader.md#the-program-page).
5. Nothing is programmed until you press the button on that page. The loader reads the image file first and blocks
   the run when the image was built for another chip than the one it found.

No hardware at all? The tool page shows how to try it on
[emulated chips](../tools/openfpgaloader.md#without-hardware-emulated-chips).

## What is on the screen

| Control | What it does |
|---|---|
| the pill and version | whether the Control Center runs, and which version it is |
| **Setup** | shows or hides the setup panel: source, Node, the tool, and the process output |
| **Check again** | looks for the GUI build, Node and the tool again |
| **▶ Start**, **■ Stop** | start and stop the Control Center |
| **⟳** | reloads its page |
| **⧉ Window** | opens it in a browser window of its own |

The **Browse** buttons inside the Control Center open the file dialog of the operating system on this computer.

## The pages, with pictures

The line **Command** at the bottom of every page is the exact `openFPGALoader` call that the form stands for.
Nothing runs until you press the red button, and **Copy** takes the command into a script.

**Hardware** says how the FPGA is reached: which USB probe, DFU or SPI instead of JTAG, a probe on another
computer by its IP address, your own pin mapping, and the bridge bitstream for writing a SPI flash through the
FPGA.

![The Hardware page](../images/lab/loader-hardware.png)

**Flash** is about the memory that the FPGA starts from: primary or secondary flash, the format, a part of it,
reading it back, protection and erasing. The yellow box marks what changes the board for good.

![The Flash page](../images/lab/loader-flash.png)

**Diagnostics** starts four checks with one click each. **Scan USB** lists the probes, **Detect FPGA** reads the
JTAG chain, **Detect flash** names the memory, and **Why did it not start?** reads the status register of a
Xilinx 7-series part and explains why DONE stayed low.

![The Diagnostics page](../images/lab/loader-diagnostics.png)

**XVC + MCU** offers the probe to Vivado over the network (Xilinx Virtual Cable), and writes the firmware of the
microcontroller that sits beside the FPGA in some Gowin parts.

![The XVC + MCU page](../images/lab/loader-xvc-mcu.png)

**Catalogs** lists the boards, cables, FPGAs and flash chips that this version of the tool knows, with a filter:

![The list of supported boards](../images/lab/loader-catalogs.png)

## How it connects to the rest

- **From HDL.** After a build that made a programming file, the designer in [HDL](hdl.md) offers
  **Open in the FPGA loader**. It shows this tab with that file chosen. It does not program anything.
- **From the catalog.** [Catalog](catalog.md) holds the FPGAs and memory chips the tool knows.
  **Open in FPGA loader** fills in the part.
- **Beside the debug probe.** Microcontrollers are flashed in [Debug probe](probe.md).
- **Without the GUI.** `GET /api/loader`, `POST /api/loader/start` (with an optional `{choice: {...}}` of `part`,
  `board`, `cable`, `mode`, `tab`) and `POST /api/loader/stop`.

## Go deeper

- [Debug probe and FPGA loader workspaces](../reference/lab.md#debug-probe-and-fpga-loader-workspaces) in the Lab
  reference: variables, API, the catalog of targets, **Why did it not start?**
- [openFPGALoader](../tools/openfpgaloader.md): the fork, how to build it, and
  [The Control Center in the Lab](../tools/openfpgaloader.md#the-control-center-in-the-lab).
- [Lecture 11: FPGA and HDL co-emulation](../lectures/11-fpga/index.md).
