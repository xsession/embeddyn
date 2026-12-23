# Design

Draw the system as a schematic, run it, and measure it with instruments, all on one screen.

| | |
|---|---|
| **Open it** | the first button of the activity bar, or **Alt+1**. The Lab opens here |
| **Needs** | nothing for python parts. Renode for firmware parts (or tick **mock hardware**), ngspice for circuits |
| **Works on** | the project file (`.yaml`). The drawing, instruments and 3-D bodies are kept in it under `metadata.gui` |

![The Design workspace with the RC-servo bench open](../images/lab-schematic.png)

## When to use it

- You want to see how the parts of a system are connected: which signal goes from where to where.
- You want to run the system and watch it: values on the pins, a scope, a meter, a moving 3-D model.
- You want to change something (a part, a wire, a load) and see what the change does.
- You want to compare two runs, or look at the frames on a bus.

## Your first five minutes

1. Start the Lab with the example that needs no firmware and no extra tool:

    ```bash
    embeddyn lab examples/mechatronics/rc-servo-lab.yaml --open
    ```

    You see a schematic: a square-wave **command**, a pulse generator, the servo and a **load** slider. Dashed orange
    wires go to the instruments. They only observe.

2. Press **▶ Run** (F5). Numbers appear on the pins. In the dock below, the scope draws command, angle and current.

    ![The instruments after the run](../images/lab-instruments.png)

3. Drag the load slider in the **Instruments** page while it runs. The servo droops: you changed the system live.
4. Click **Split** above the drawing. The schematic and the moving servo stand side by side.

    ![Split view: schematic and 3-D](../images/lab-split.png)

5. When the run has ended, drag the time cursor in the dock, or press **⟲ replay**. Every instrument follows it.
6. Open **Metrics** in the dock. These are the same numbers the command line prints for this project.
7. Press **▶ Run** again, then open **Runs**. Click the new run: the Lab compares it with the one before.

[Tutorial 11](../tutorials/lab.md) goes on from here and builds a small system from an empty sheet.

## What is on the screen

| Area | What it does |
|---|---|
| Toolbar | **New**, **Open ▾** (examples, a project file, a Wokwi project), **Save** (Ctrl+S), **Save as…**, **YAML** (shows the project file), **Check** (F8, the design rule check) |
| Run group | **▶ Run** (F5), pause, stop, **mock hardware**, **real-time ×** with a speed factor |
| **Windows ▾** | opens **Schematic**, **3-D model** or **Analysis** in a browser window of its own |
| Parts library (left) | search, and drag a part onto the sheet. **＋ Component…**, **＋ Board…**, **＋ Display…**, **＋ Actuator…** and **＋ Emulation…** make parts of your own |
| View tabs | **Schematic**, **Breadboard**, **Circuit**, **Scan**, **3-D view**, **Split** (see below) |
| Drawing tools | undo and redo, **Groups**, **Close all** / **Open all**, **Arrange**, **Group** (Ctrl+G), **Repeat…** (Ctrl+D), **Ungroup**, **Wires: square / curved**, **live values on pins**, **Fit** (F) |
| Inspector (right) | the selected part, wire or group: parameters, options, pins |
| Dock (bottom) | **Instruments**, **Console**, **DRC**, **Metrics**, **Runs**, **Analyzer**; the time cursor, **⟲ replay**, **follow** and **CSV** |

The six views show the same project in different ways:

| View | Use it to |
|---|---|
| **Schematic** | wire parts by their signals. Green is a net, blue a coupling, dashed orange a probe, thick brown a bus |
| **Breadboard** | see an ngspice circuit as on a solderless breadboard, with **Meter** and **Scope** on the desk |
| **Circuit** | draw the same circuit with standard symbols, run it and **Analyze** it as in LTspice |
| **Scan** | read a printed schematic, board photos or board files into a netlist and import it as a board |
| **3-D view** | watch the mechanism, or the bench with its boards and instruments |
| **Split** | schematic and 3-D side by side |

And the dock pages:

| Page | What it shows |
|---|---|
| **Instruments** | the oscilloscopes, multimeters, gauges, sliders and switches you dropped on the sheet |
| **Console** | messages of the run |
| **DRC** | what **Check** found: connections, boards and collisions |
| **Metrics** | the results of the project's `metrics:` section |
| **Runs** | every run that was kept; click one to compare two |
| **Analyzer** | decoded bus and radio traffic: **Packets** or **Changes**, a filter, **Send…**, **⚡ Medium…**, pcap export |

## How it connects to the rest

- A saved project runs unchanged on the command line: `embeddyn mechatronics run <project>.yaml`.
- Parts come from other workspaces: [Builder](builder.md) (equation parts), [Catalog](catalog.md) (components and
  dev boards), [Control](control.md) (controllers), [States](states.md) (state machines).
- The chips on the sheet get their pin plan in [Pins](pins.md), their FPGA design in [HDL](hdl.md), and their wires
  become a harness in [Harness](harness.md).
- **⇄ Connections** in the status bar lists what the open project links to in each tool.
- Defaults for new projects and for running are in [Settings](settings.md).

## Go deeper

- Reference: [screen layout](../reference/lab.md#screen-layout), [building a system](../reference/lab.md#building-a-system),
  [running and measuring](../reference/lab.md#running-and-measuring), [run history](../reference/lab.md#run-history),
  [files](../reference/lab.md#files).
- The views: [breadboard](../reference/lab.md#breadboard-view) ([guide](../guides/breadboard.md)),
  [circuit](../reference/lab.md#circuit-view) ([analyses](../guides/circuit-analysis.md)),
  [scan](../reference/lab.md#scan-view) ([guide](../guides/schematic-scan.md)).
- [Design rules](../guides/design-rules.md) and [dev boards in the Lab](../guides/dev-boards.md).
- The analyzer: [buses, radios and the analyzer](../reference/multiboard-comms.md#in-the-lab).
- Parts of your own: [Renode emulations](../reference/lab.md#renode-emulations-of-your-own),
  [actuators](../reference/lab.md#actuators-of-your-own), [your own board](../guides/your-own-board.md).
- [Tutorial 11: building and running in the Lab](../tutorials/lab.md) and
  [lecture 1: co-simulation and the Lab](../lectures/01-cosimulation/index.md).
