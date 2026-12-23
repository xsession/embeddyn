# FPGA loader

Program a real FPGA, or its flash, with the bitstream you built.

| | |
|---|---|
| **Open it** | the **FPGA loader** button of the activity bar (no keyboard shortcut) |
| **Needs** | the `externals/openFPGALoader` submodule, the GUI's build in its `gui/` folder (`npm ci && npm run build`, Node 20 or newer), an `openFPGALoader` program, and a programmer on USB for real work |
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
