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
| **Station ▾** | shares the boards and tools of this computer in your VPN, or uses those of [another one](stations.md) |
| **Windows ▾** | opens **Schematic**, **3-D model** or **Analysis** in a browser window of its own |
| Parts library (left) | search, and drag a part onto the sheet. **＋ Add component…** opens the [one window](builder.md) for ready parts and for making your own |
| View tabs | **Schematic**, **Breadboard**, **Circuit**, **Scan**, **3-D view**, **Split** (see below) |
| Drawing tools | undo and redo, **Groups**, **Close all** / **Open all**, **Arrange**, **Group** (Ctrl+G), **Repeat…** (Ctrl+D), **Ungroup**, **Wires: square / curved**, **live values on pins**, **Fit** (F) |
| Inspector (right) | the selected part, wire or group: parameters, options, pins |
| Dock (bottom) | **Instruments**, **Console**, **DRC**, **Metrics**, **Runs**, **Analyzer**; the time cursor, **⟲ replay**, **follow** and **CSV** |

### The views and the dock, with pictures

A run of the servo bench. The numbers at the pins, the instruments and the 3-D view all follow the same clock:

![Pressing Run and moving the load while the servo follows its command](../images/lab/design-run.gif)

**Breadboard** builds the circuit of the project on a solderless breadboard, with its modules around it. Every
wire can be followed; the badge **matches netlist** says that board and circuit are the same.

![A MOSFET bridge on the breadboard](../images/lab/design-breadboard.png)

**Circuit** shows the same bridge with standard symbols. Drag from pin to pin to wire, press **Run**, then click a
net for its voltage or a part for its current.

![The same bridge as a circuit](../images/lab/design-circuit.png)

**Runs** in the dock keeps every run. Choose one and the Lab lays it over another: first a line that says what
differs, then the signals on top of each other.

![Two runs of the servo compared](../images/lab/design-runs.png)

**Analyzer** decodes what goes over buses and radios: here two boards that talk over a serial line. The upper part
is the time line, the table has one row for each packet, and the filter line works as in Wireshark.

![Two boards on a serial line, with their bytes](../images/lab/design-analyzer.png)

### The properties of a placed part

Click a part: the inspector shows it as a form. Every change counts from the next run, and Ctrl+Z takes it back.

**A firmware board** has these sections:

| Section | What you change there |
|---|---|
| **Firmware** | the program. Below it: what kind of file it is, its processor and its age, and a message when it is missing or made for another processor. **Demo** puts the board's own program back |
| **Signals** | what of the chip is on the schematic. Open one to change its label, pin, kind, *active low*, scale or unit; **＋ Signal** adds a pin, an analog input or a variable of the firmware. Pins go by their name on the chip (`PA5`), variables by their name in the program |
| **Communication** | serial ports, CAN and the chips on I2C and SPI in one list, with a green dot where something is connected. Open one to change or remove it; the **＋** buttons below add more |
| **Displays**, **Speakers**, **FPGA** | their settings, on boards that have them |
| **Emulation** | the Renode script, its time limits and values |

**Adding communication.** The **＋** buttons under the list show what the chip has, so nothing has to be written into a Renode
script:

- **UART**: one click gives the part a pin with what the firmware prints on that port. Wire a **Serial monitor** (Instruments) to it.
- **CAN**: one click puts the controller on a CAN bus of the project. Every part on the same bus hears its frames, and the
  Analyzer shows them. Two controllers get a bus each; the row sets which bus it sends on and listens to.
- **LINK**: connects a serial port to other boards. Press **＋ usart1** there on one board and the port you want on the other:
  both are on the line `serial`, and the same line name is what joins them. TX and RX are crossed for you. See below.
- **I2C, SPI**: choose a chip from the list (more than 200 sensors and converters have a model), and its address or chip-select
  pin. What it measures becomes inputs of the part: wire a slider or a sensor signal to them, and the firmware reads that value
  from the chip. An address that is taken already is refused. Several chips on one SPI each need a chip select.

**Two boards talking to each other.** CAN and UART do it: put a controller or a port of each board on the same bus or line.
A ready example is `examples/mechatronics/serial-link.yaml`; build its firmware first with
`make -C examples/mechatronics/firmware/serial-link-f405`.

- **Over UART**, every byte passes as it is, text or not. The Analyzer shows the traffic with the board that sent it. A port can
  go to a Serial monitor and be on a line at once. With three boards on one line, everyone hears everyone, as on RS-485. A second port
  of a board gets a line of its own (`serial2`).
- **When it arrives:** in the simulation step after the one it was sent in, one byte after the other at the **Speed** of the line.
  With a step of 1 ms an answer is back after 2 to 3 ms, however fast the line is. Make the step smaller for a protocol with
  short time limits.
- **Speed** is yours to set, as the firmware has it: it cannot be read from the emulation. Boards on one line with different
  speeds get a warning, but the bytes still pass.
- **I2C and SPI cannot link two microcontrollers yet.** The emulated STM32 SPI is always the master, and so, on most families, is
  I2C. What you add on them is a sensor or another chip for one board.

"has no CAN controller in the emulation" means what it says: most often the real chip has none either (STM32F411), but a few
platform files leave it out (`stm32f103`; `stm32f103xb` has it).

**Many signals.** The **Pin map** shows the chip's ports as a grid: blue goes into the chip, green comes out, an outline marks a
pin with a message. Click a used pin to open its signal, an empty one to add it. (Which pins the package of the chip brings
out is not known here.) From 13 signals on, they fold into groups by port or by kind, with a search and the filters **In**,
**Out**, **No wire** and **Problems**. Drag the panel's edge to make it wider.

A signal keeps its name and its direction, because wires use them; remove it and add another to change those. When you choose
another program, the signals that are variables follow by name to their new address. Signals that come from a file are shown
as they are; **Change them here** copies them into the part.

**Other parts** show their own values (one you changed is marked; empty it to go back), or the file and settings of their
circuit, FMU, recording, Webots world or MuJoCo model. **How it is simulated** and **Options as text (YAML)** are folded at the
end; the text holds everything, also what the form has no field for.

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
