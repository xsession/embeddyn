# The Lab, tab by tab

The Lab is embeddyn in the browser: one window with twenty tabs ("workspaces") on the bar at the left. Each tab does
one job of a product's engineering, and they all work on the same project. This section has one short page for each
tab: what it is for, a first five minutes, what is on the screen and where to read more.

```bash
./run.sh                                                       # Linux, macOS (Windows: .\run.bat)
embeddyn lab examples/mechatronics/rc-servo-lab.yaml --open    # or: with a project
```

Both open the Lab at `http://127.0.0.1:8710`.

![The Lab's 20 tabs, by the job they do](../diagrams/lab-tabs.drawio.svg)

## Which tab do I need?

| I want to… | Tab | Key |
|---|---|---|
| draw a system, run it, measure it, compare runs | [Design](design.md) | Alt+1 |
| plot what a running firmware sends, read and write its variables | [Monitor](monitor.md) | Alt+2 |
| design a filter, a match or an amplifier; analyse an antenna or a noise spectrum | [RF / EMC](rf.md) | Alt+3 |
| look inside a firmware image without its source | [Firmware RE](firmware.md) | Alt+4 |
| start and stop Renode, OpenOCD or native sessions | [Emulation](emulation.md) | Alt+5 |
| find a sensor, display, actuator or programming target | [Catalog](catalog.md) | Alt+6 |
| make a part of my own for the schematic | [Builder](builder.md) | Alt+7 |
| assign the pins of a microcontroller and export a firmware project | [Pins](pins.md) | Alt+8 |
| read the logs of a session and find why it crashed | [Logs](logs.md) | Alt+9 |
| set folders, tools and defaults | [Settings](settings.md) | Alt+0 |
| design the logic inside an FPGA | [HDL](hdl.md) | |
| draw the wiring harness between the boards | [Harness](harness.md) | |
| design the enclosure and the mechanism, check air flow and heat | [Mechanical](mechanical.md) | |
| draw the state machine of the firmware and watch it run | [States](states.md) | |
| design the operator's screens | [UI](uidesign.md) | |
| design a controller and get its code | [Control](control.md) | |
| make light effects for an LED chain or matrix | [LEDs](leds.md) | |
| flash and debug a real chip | [Debug probe](probe.md) | |
| load a real FPGA | [FPGA loader](loader.md) | |
| measure the real board and compare it with the emulation | [Bench](bench.md) | |
| see the radio spectrum, record it, test a transmitter (HackRF One) | [SDR](sdr.md) | |

## Finding your way

The bar orders the tabs by the kind of work, with a small caption above each group: **PROJ** (Design, Catalog,
Builder), **FW** (Pins, States, UI, LEDs, Control, Firmware RE), **RUN** (Emulation, Monitor, Debug probe, Logs),
**FPGA** (HDL, FPGA loader), **HW** (Harness, Mechanical, RF / EMC) and **TEST** (Bench, SDR).

| I want to… | Do this |
|---|---|
| see every tab with what it is for | the grid button at the foot of the bar, or ++ctrl+shift+k++ |
| have only the tabs of today's work in the bar | in that window, choose a kind of work (**Firmware**, **FPGA**, **Electronics**, …) or untick **in bar** on single tabs. A tab taken out is still there: it opens from that window and from the search |
| find a function without knowing its tab | **Search** in the toolbar, or ++ctrl+k++. It looks at the buttons, tabs and fields of every workspace by their names and explanations, at the pages of the test bench, and at the documentation. Choosing a function opens its tab and marks it; it is not pressed for you |
| read the documentation without leaving the Lab | **Help** in the toolbar. ++f1++ opens the page of the tab you are in |
| put a tab on another screen | open it in a window of its own, see below |

## A tab in a window of its own

Every tab opens in its own window, for a second screen or to see two workspaces at once:

- ++shift++ + click (or the middle button) on the tab in the bar, or the right button and **Open in a window of its own**,
- the ⧉ button next to the workspace's name in the toolbar, or ++ctrl+shift+o++,
- the ⧉ on the tab's card in **All workspaces**,
- **Windows ▾ → … in a window of its own**.

The window shows that one workspace and works on the project of the Lab window it came from: it is the same project,
not a copy, so what is changed in one window is changed in the other. In the Lab window the tab is marked with ⧉ and
its place says where the workspace is, with **Show that window** and **Bring it back here**.

To have everything in one window again, choose **Windows ▾ → Collect all windows here** (or the same from the right
button on any tab): the windows close, also those of the Design views, and their workspaces are in the Lab window. A
single window goes back with its **⇤ Back to the Lab window** button. Closing or reloading the Lab window closes its
windows. The browser must allow pop-ups for the Lab's address.

!!! note
    A window is a view of its Lab window, so a jump to another workspace made inside it (for example "show on the
    schematic") opens that workspace in the Lab window.

!!! warning "Save before moving a workspace"
    The project is shared between the windows, but what a workspace holds beside it is not: values typed into a
    form and not yet applied or saved, or unsaved work inside a framed tool (Pins, HDL, Harness, States, UI, Bench …),
    stay in the window where they were made. Save in the tool before opening it in a window and before sending it
    back. When a framed tool returns, the Lab window says that its view is from before and offers **Reload**.
    A run is started from the Lab window; the Design window shows it but has no Run buttons.

## Several Labs side by side

`embeddyn lab` can be started as often as needed, for example one Lab per project. Each takes a port of its own:
the first `8710`, the next the next free port (`8711`, …), unless `--port` names one. Each Lab also gets a number, a
name and a colour: **Lab**, **Lab 2**, **Lab 3** …, or the name given with `--name "Servo rig"`.

As soon as more than one Lab runs, every window says which Lab it belongs to: a chip with the colour and the name next
to the logo, a line in that colour along the top, and the name and the port in the status bar and in the window's
title. A tab opened in a window of its own carries the same chip, as **window of** *name*, so its parent Lab is seen
at a glance; **Show the Lab window** brings that parent to the front. **Windows ▾ → Labs running** lists the other Labs
with their projects and opens them.

Each Lab has its own project, runs and tools. What they share is the data folder (parts, settings, run history) and
the hardware: a debug probe, a serial port or a radio can be used by one Lab at a time.

## Two kinds of tab

**Native tabs** are part of the Lab itself: Design, Monitor, RF / EMC, Firmware RE, Emulation, Catalog, Builder,
Logs, Settings, LEDs and Control. They need nothing beyond embeddyn.

**Tool tabs** show a program of its own, kept in its own repository and fetched as a submodule under `externals/`:
Pins, HDL, Harness, Mechanical, States, UI, Debug probe, FPGA loader and Bench. The Lab starts the tool, shows it in a
frame and adds the buttons that pass the project to it and bring its result back. A tool tab that is not installed
says what is missing; the other tabs work without it. Each tool has its own manual, shown under
[Tools](../tools/index.md).

## A product, from left to right

A typical path through the tabs, for a board with a motor:

```mermaid
flowchart LR
  C[Catalog<br/>find the parts] --> P[Pins<br/>assign the MCU pins]
  P --> D[Design<br/>wire, run, measure]
  K[Control<br/>tune the loop] --> D
  S[States<br/>firmware logic] --> D
  D --> M[Monitor<br/>watch the firmware]
  D --> R[Debug probe<br/>flash the real chip]
  R --> B[Bench<br/>measure the real board]
  B -- "measured run beside the emulated run" --> D
```

You do not have to use them all. Start with [Design](design.md) and
[Tutorial 11](../tutorials/lab.md); open another tab when you meet its question.

## Go deeper

* [Lab reference](../reference/lab.md): every control, file format and HTTP route.
* [How the Lab works](../theory/lab.md): what happens between the browser and the simulators.
* [Video tutorials](../embeddyn-tutorial/index.md): recorded Lab sessions, from installing to your own board.
