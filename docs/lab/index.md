# The Lab, tab by tab

The Lab is embeddyn in the browser: one window with twenty-eight tabs ("workspaces") on the bar at the left. Each tab does
one job of a product's engineering, and they all work on the same project. This section has one short page for each
tab: what it is for, a first five minutes, what is on the screen and where to read more.

```bash
./run.sh                                                       # Linux, macOS (Windows: .\run.bat)
embeddyn lab examples/mechatronics/rc-servo-lab.yaml --open    # or: with a project
```

Both open the Lab at `http://127.0.0.1:8710`.

![The Lab's tabs, by the job they do](../diagrams/lab-tabs.drawio.svg)

New since you last looked? [What is new in the Lab](whats-new.md). Whole machines on video: [Machines](../machines/index.md).

## Which tab do I need?

| I want to… | Tab | Key |
|---|---|---|
| draw a system, run it, measure it, compare runs | [Design](design.md) | Alt+1 |
| plot what a running firmware sends, read and write its variables | [Monitor](monitor.md) | Alt+2 |
| design a filter, a match or an amplifier; analyse an antenna or a noise spectrum | [RF / EMC](rf.md) | Alt+3 |
| design an antenna and let two of them hear each other | [Antenna designer](antenna.md) | |
| connect ESP32, ESP8266 and nRF52840 by Wi-Fi and Bluetooth, and see who hears whom | [Radio networks](radio.md) | |
| send a GPS position over LoRa with a TTGO LoRa32 and a NEO-6M | [LoRa and GPS](lora-gps.md) | |
| send a text message or a position over the mobile network (SIM900, BG96) | [Mobile network modems](modems.md) | |
| turn a radar dish, steer the beam of an array, find and follow targets | [Radar and beam-forming arrays](radar.md) | |
| see which code of the firmware runs, how often, and what never runs | [Performance](performance.md) | |
| see where, when and for what a machine needs power | [Power](power.md) | |
| let a real board, sensor or motor take part in a run | [Hardware](hardware.md) | |
| use a board or an instrument that is plugged into another computer | [Hardware at another computer](stations.md) | |
| know when the orders of a whole production hall are ready, and how many tools they take | [Hall](hall.md) | |
| learn to fly an FPV drone, race it, or try a flight controller on one | [Drone](drone.md) | |
| burn a CD, DVD or Blu-ray, see its marks, or give a program an optical drive | [Disc](disc.md) | |
| put files on a floppy, look at its tracks, or give a program or a virtual machine a floppy drive | [Floppy](floppy.md) | |
| look inside a firmware image without its source | [Firmware RE](firmware.md) | Alt+4 |
| start and stop Renode, OpenOCD or native sessions | [Emulation](emulation.md) | Alt+5 |
| find a sensor, display, actuator or programming target | [Catalog](catalog.md) | Alt+6 |
| make a part of my own for the schematic, or a whole machine | [Builder](builder.md) | Alt+7 |
| assign the pins of a microcontroller and export a firmware project | [Pins](pins.md) | Alt+8 |
| read the logs of a session and find why it crashed | [Logs](logs.md) | Alt+9 |
| ask about the project, or let a model build and test | [AI assistant](assistant.md) | Alt+A |
| set folders, tools and defaults | [Settings](settings.md) | Alt+0 |
| design the logic inside an FPGA | [HDL](hdl.md) | |
| draw the wiring harness between the boards | [Harness](harness.md) | |
| design the enclosure and the mechanism, check air flow and heat | [Mechanical](mechanical.md) | |
| make a blower quieter by the shape of its blades and chamber | [Fan](fan.md) | |
| design a cryostat for an MRI magnet, a quantum computer or a lab, and learn how to build it | [Cryo](cryo.md) | |
| design gears and belt pulleys, and find teeth for a speed | [Gears](gears.md) | |
| design a mechanical watch, see it run, or measure a real one | [Watch](watch.md) | |
| cut or engrave something with a laser | [Laser](laser.md) | |
| slice a model and print it | [Slicer](slicer.md) | |
| scan a patient or a point source with a SPECT camera and see what its firmware does to the image | [Medical scanner](scanner.md) | |
| see how a table that carries a patient is kept from falling: two brakes, two sensors, a safety node | [Patient table](patient-table.md) |
| make a CT scan with four controllers and an FPGA, break something, and see it in the image | [CT scanner](ct.md) |
| build an X-ray detector from real modules: for a CT, a belt or a flat panel | [X-ray detector of real modules](detectors.md) |
| test the CT with the accreditation phantom, beside the values of a real scanner | [Is the CT realistic?](ct-phantom.md) |
| take one patient through a CT and a SPECT scanner, align the two, and lay their images over each other | [SPECT/CT scanner](spect-ct.md) |
| follow a tracer with a PET ring: find pairs of photons in an FPGA, correct them, and calculate the image | [PET scanner](pet.md) |
| take one patient through CT, PET and SPECT, and look at the three images over each other | [CT, PET and SPECT](whole-scanner.md) |
| draw the state machine of the firmware and watch it run | [States](states.md) | |
| design the operator's screens | [UI](uidesign.md) | |
| design a controller and get its code | [Control](control.md) | |
| make light effects for an LED chain or matrix | [LEDs](leds.md) | |
| flash and debug a real chip | [Debug probe](probe.md) | |
| find a fault in the FPGA design, or in the firmware of a processor inside it | [FPGA debug](fpga-debug.md) | |
| load a real FPGA | [FPGA loader](loader.md) | |
| measure the real board and compare it with the emulation | [Bench](bench.md) | |
| see the radio spectrum, record it, test a transmitter (HackRF One) | [SDR](sdr.md) | |
| see how hot, how busy and how full this computer is, and test it | [Computer](computer.md) | |

## Finding your way

The bar orders the tabs by the kind of work, with a small caption above each group:

| Group | Tabs |
|---|---|
| **PROJ** | [Design](design.md), [Catalog](catalog.md), [Builder](builder.md) |
| **FW** | [Pins](pins.md), [States](states.md), [UI](uidesign.md), [LEDs](leds.md), [Control](control.md), [Firmware RE](firmware.md) |
| **RUN** | [Emulation](emulation.md), [Monitor](monitor.md), [Performance](performance.md), [Power](power.md), [Hardware](hardware.md), [Hall](hall.md), [Drone](drone.md), [Disc](disc.md), [Floppy](floppy.md), [Debug probe](probe.md), [Logs](logs.md) |
| **FPGA** | [HDL](hdl.md), [FPGA debug](fpga-debug.md), [FPGA loader](loader.md) |
| **HW** | [Harness](harness.md), [Mechanical](mechanical.md), [Fan](fan.md), [Cryo](cryo.md), [Gears](gears.md), [Watch](watch.md), [Laser](laser.md), [Slicer](slicer.md), [RF / EMC](rf.md) |
| **TEST** | [Bench](bench.md), [SDR](sdr.md), [Computer](computer.md) |

**Close** in the toolbar closes the project: it ends a run, asks whether to save changes, and leaves the Lab empty, also the next time it starts.

[Settings](settings.md) stands at the foot of the bar, and the [AI assistant](assistant.md) opens beside any tab.

**All workspaces** shows every tab with what it is for, and lets you choose which ones stand in the bar:

![All workspaces, by group, with the kinds of work at the top](../images/lab/all-workspaces.png)

**Search** finds a button or a field without knowing its tab. Here `oscillo` finds the instrument, the page of the
test bench and the place where a file of an oscilloscope is read:

![Searching for an oscilloscope](../images/lab/search.png)

| I want to… | Do this |
|---|---|
| see the names of the tabs in the bar | the button at the top of the bar, or drag its right edge. The bars of Pins, HDL, Harness, Debug probe, FPGA loader, Bench and Computer work the same way |
| have only the tabs (and tools) of what I do | **Modules…** in the window of all workspaces, see [Choose what you install](../getting-started/modules.md) |
| see every tab with what it is for | the grid button at the foot of the bar, or ++ctrl+shift+k++ |
| have only the tabs of today's work in the bar | in that window, choose a kind of work (**Firmware**, **FPGA**, **Electronics**, …) or untick **in bar** on single tabs. A tab taken out is still there: it opens from that window and from the search |
| find a function without knowing its tab | **Search** in the toolbar, or ++ctrl+k++. It looks at the buttons, tabs and fields of every workspace by their names and explanations, at the pages of the test bench, and at the documentation. Choosing a function opens its tab and marks it; it is not pressed for you |
| find a part of a large machine, or look at one subsystem alone | **⌂ Whole machine** in the status bar, see [Build a whole machine](builder.md#one-subsystem-alone) |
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
single window goes back with its **⇤ Back to the Lab window** button. The browser must allow pop-ups for the Lab's
address.

What is typed into a workspace's fields goes along: to the window when it opens, and back when it closes (by its
button, by **Collect**, or by its ✕).

| When the Lab window… | its windows… |
|---|---|
| is loaded again (++f5++) | stay, wait, and join it again with what was typed in them |
| is closed | stay and say so. **Carry on here as the Lab window** turns one of them into the Lab (the project opens as it was last saved); that window then offers to **take over** the others |
| is closed and the Lab is opened anew in a tab of its own | cannot join it, because a browser keeps windows apart that did not open each other. The new Lab offers to **close** them and gets what was typed in them |

Where the browser does not let one window bring another to the front (Firefox does not by default), the title of the
window that was asked for blinks **◉ HERE ◉** for a few seconds, so that it is found among the windows and tabs.

!!! note
    A window is a view of its Lab window, so a jump to another workspace made inside it (for example "show on the
    schematic") opens that workspace in the Lab window.

!!! warning "Framed tools: save before moving them"
    A framed tool (Pins, HDL, Harness, States, UI, Bench, SDR …) is a page of its own inside the Lab, and a browser
    cannot move a running page to another window. Its window therefore starts the tool anew: work in the tool that is
    not saved stays in the window where it was made. Save in the tool before opening it in a window and before sending
    it back. When a framed tool returns, the Lab window says that its view is from before and offers **Reload**.
    Also not moved: what a workspace keeps outside its fields and has not saved, such as a drawing in progress.
    A run is started from the Lab window; the Design window shows it but has no Run buttons.

## After an update

The Lab reads its pages from the disk at every visit, but its program once, at the start. When embeddyn was updated while
the Lab runs, a note at the foot says so. **Start it again now** restarts the program under the open window: the project
stays, unsaved changes too; a run that is going on ends. On Windows, close the Lab and open it.

When the Lab's program was closed or has stopped while its page is open, the page says **The Lab does not answer** (before,
only "Failed to fetch" stood there). Start the Lab again on the same port and leave the page open: it carries on by itself.

## Several Labs side by side

`embeddyn lab` can be started as often as needed, for example one Lab per project. Each takes a port of its own:
the first `8710`, the next the next free port (`8711`, …), unless `--port` names one. Each Lab also gets a number, a
name and a colour: **Lab**, **Lab 2**, **Lab 3** …, or the name given with `--name "Servo rig"`.

As soon as more than one Lab runs, every window says which Lab it belongs to: a chip with the colour and the name next
to the logo, a line in that colour along the top, and the name and the port in the status bar and in the window's
title. A tab opened in a window of its own carries the same chip, as **window of** *name*, so its parent Lab is seen
at a glance; **Show the Lab window** brings that parent to the front. **Windows ▾ → Labs running** lists the other Labs
with their projects and opens them.

Labs that start at the same moment still get different numbers.

Each Lab has its own project, runs and tools. What they share is the data folder (parts, settings, run history) and
the hardware, and the Lab guards both:

- **The same project in two Labs.** Both say so in a note. The Lab that saves second is told that the file was
  written since it opened it, by which Lab, and asks before it writes over it. The same holds for a file changed by an
  editor.
- **Hardware.** A debug probe, a programming cable, the instruments on the bench or a radio serve one program at a
  time; no software can share them. In the Debug probe, FPGA loader, Bench and SDR tabs a note names the other Labs
  that run, so that the hardware is used in one of them.
- **Separate data.** To keep the parts, settings and run history of two Labs apart as well, start one with another
  data folder: `EMBEDDYN_LOCAL_DATA_DIR=~/lab-b embeddyn lab`. Such Labs do not list each other.

## Two kinds of tab

**Native tabs** are part of the Lab itself: Design, Catalog, Builder, LEDs, Control, Firmware RE, Emulation, Monitor,
Performance, Power, Hardware, Hall, Logs, Fan, RF / EMC and Settings. They need nothing beyond embeddyn.

**Tool tabs** show a program of its own, kept in its own repository and fetched as a submodule under `externals/`:
Pins, HDL, Harness, Mechanical, States, UI, Debug probe, FPGA loader, Bench, SDR (a page of the bench) and Computer. The Lab starts the tool, shows it in a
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
