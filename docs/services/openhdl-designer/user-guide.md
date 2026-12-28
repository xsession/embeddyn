# User guide

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openhdl-designer/docs/user-guide.md. Do not edit here. -->
!!! info "This page belongs to OpenHDL Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/user-guide.md`](https://github.com/xsession/openhdl-designer/blob/940d69caf4e8a6914933f6c55b4a1ff47d71fc43/docs/user-guide.md). To change it, change it there.


This page describes the screen of OpenHDL Designer: its parts, the ten workspaces, the menus and the keys.
If you have not started the program yet, read [Getting started](getting-started.md) first.

## The screen

![The Design workspace: the project navigator, the block diagram, the properties and the messages](assets/docs-images-design.png)

| Part | Where | What it is for |
| --- | --- | --- |
| Menu bar | Top | **File**, **Edit**, **View**, **Processing**. At the right end it says **local service** or **no local service**. |
| Toolbar | Under the menu bar | New, open, save, undo, redo; **Generate**, **Simulate**, **Compile**; the debug target switch and **Debug**; the project name and file; the pane buttons; the theme. |
| Rail | Left edge | The ten workspaces. Click one to open it. |
| Project navigator | Left | The components of the project. The tab **Hierarchy** shows them as a tree from the top unit; the tab **Library** shows them by library. Click a component to open it; right-click for more. |
| Editor | Middle | The open workspace. |
| Properties | Right | The properties of what you selected in the design diagram. It is shown with the design diagram only. |
| Messages | Bottom | The tab **Messages** lists the results of the integrity checks and of lint; click a message to go to its place. The tab **Transcript** shows what the designer and the tools did. |

### Panes

Every pane can be resized and closed.

- Drag the bar beside a pane to resize it.
- Drag the bar to the edge, press its arrow or press the ✕ of the pane to close it. The bar stays at the edge and
  opens the pane again.
- Double-click a bar to get the first size back.
- **Editor only** in the toolbar closes all panes; the same button brings them back.
- The sizes are remembered. **View > Reset all pane sizes** forgets them.

## The workspaces

One project file holds everything. Each workspace shows a part of it.

| Workspace | What it is for |
| --- | --- |
| **Project** | The summary: device, top unit, counts and the state of the checks. The settings are here too: default language and output directory. |
| **Library** | Every component and bus definition, by vendor, library, name and version. Make a new component or bus definition here, and import or export IP-XACT. |
| **Component** | The open component, in sections: **General**, **Parameters**, **Ports**, **Bus interfaces**, **Memory maps**, **Address spaces**, **Implementation** and **File sets**. |
| **Design** | The inside of the open component: the block diagram (tab **Diagram**), its state machines (tab **State machine**) and its truth tables (tab **Truth table**). |
| **Memory** | The address spaces of the bus masters and the register maps they reach, with addresses. |
| **Pins** | The FPGA device, the pin of each port (location, I/O standard, pull, drive, slew) and the clocks. |
| **HDL** | The generated files. Read them, download one, or write all of them to the project folder. |
| **Simulation** | The simulation setup, the generated testbench, the run, and the wave window. |
| **Build** | Compilation: analysis, synthesis, place and route, bitstream; and the reports. |
| **Debug** | The design running on the emulator or on the FPGA, with live pins. |

### Project

Read the state of the project at a glance and open a component from the list. Under **Settings** you choose the
**Default language** and the **Output directory**. The output directory is a folder inside the project, in the
data folder of the server. **Write generated files** puts the files there. When the field is empty, the folder is
`generated`.

### Library

The library lists components and bus definitions. The built-in bus definitions are clock, reset, interrupt,
APB4, AXI4-Lite, AXI4-Stream, Wishbone, Avalon-MM, UART, SPI, I2C and GPIO. You can add your own with
**New bus definition**. **Import IP-XACT** reads IP-XACT documents into the project; **Export IP-XACT** writes
the components, designs and bus definitions as IP-XACT 1685-2014.

### Component

![The Component workspace](assets/docs-images-component.png)

A component is a design unit: a module in Verilog, an entity in VHDL.

- **Ports** and **Parameters** are its interface.
- **Bus interfaces** group ports into a bus (master, slave, mirrored, system or monitor) with a port map.
- **Memory maps** hold address blocks, registers and bit fields. A register bank, a C header and a register
  page are generated from them.
- **Address spaces** describe what a master can address.
- **Implementation** is the body: text, a state machine or a truth table.
- **File sets** list source files that belong to the component.

### Design

The **Diagram** shows the instances inside the open component, in columns. Connect two bus interfaces with one
line; connect single ports with a wire. No block lies on another, and a drawing that you have not moved stays
fitted to the window. Select a block to make its wires stand out and to see its properties at the right.

The **State machine** tab shows a machine as a drawing and, beside it, as an outline.

- A state has `entry/`, `do/` and `exit/` statements.
- A transition has a label of the form `[condition]/ action`.
- Drag states, lines and labels in the drawing. In the outline, drag an arrow to another state.
- Transitions are tested in the order shown. The one without a condition comes last.

In the generated SystemVerilog, the exit of the old state, the action of the transition and the entry of the new
state run in the clock cycle in which the transition is taken.

!!! note
    States inside of states are not supported, and the VHDL output has no state machines yet.

The **Truth table** tab holds tables with input and output columns. Synthesizable code is generated from them.

### Memory

For each bus master this workspace shows what it can reach: the slaves, their base addresses and their
registers. Address overlaps show here and in the messages.

![The Memory workspace](assets/docs-images-memory.png)

### Pins

![The Pins workspace](assets/docs-images-pins.png)

This workspace shows the FPGA pins page of the separate project
[pin_configurator](https://github.com/xsession/pin_configurator): a package view and an assignment table. The
pins are stored in the project file. The page reads and writes QSF, SDC, XDC, PCF, LPF, UCF, CST and PDC files.

The server looks for a folder named `pin_configurator` beside the folder of OpenHDL Designer. You can name
another folder with the setting `OPENHDL_PIN_CONFIGURATOR`. Without it the workspace says where it looked.

### HDL

![The generated files](assets/docs-images-hdl.png)

The list **Generated files** has one HDL file for each component, and the register banks, C headers, register
pages and constraint files. **Download file** saves the shown file through the browser. **Write all to the
project folder** does the same as **File > Write generated files**.

The model is the source of truth: the same project always gives the same files. Do not edit generated files;
put handwritten code into a text implementation of a component instead.

### Simulation

![A simulation run: the testbench is compiled and the waves appear](assets/docs-images-simulate.gif)

| Control | Meaning |
| --- | --- |
| **Simulator** | Icarus Verilog or Verilator |
| **Clock**, **Period ns** | The clock input of the top unit and its period |
| **Reset**, **Active**, **Reset ns** | The reset input, its active level and how long it is held |
| **Run ns** | The length of the run |
| **Compile and run** | Generates the testbench, compiles and runs it |

After a run, **Structure** shows the design hierarchy and **Objects** the signals of the selected unit.
Double-click a signal to add it to the wave window. The wave window has a cursor, a marker, a choice of radix
and stepping from edge to edge.

The lower pane has three tabs: **Transcript** (the output of the tools), **Stimulus** (timed values for the
inputs, besides clock and reset) and **Testbench** (the generated testbench).

!!! note
    The testbench is SystemVerilog. A design with VHDL units cannot be simulated here yet.

![The wave window after a run](assets/docs-images-simulation.png)

### Build

![A finished compilation of the demo design for an iCE40](assets/docs-images-build.png)

**Start compilation** runs the tasks in order: **Analysis and elaboration**, **Synthesis**, **Place and route**
and **Assembler**. Each task shows its state.

| Tab | Content |
| --- | --- |
| **Flow summary** | State of the flow, project, top-level entity, family, device, total cells, Fmax, programming file |
| **Resource usage** | The cell types and how many of each |
| **Clock crossings** | Every path between two clocks and what protects it. Press **Check clock crossings**. |
| **Netlist viewer** | The elaborated design, before technology mapping |
| **Messages** | The output of the tools |
| **Toolchain** | The tools the server found, with path and version |

What the flow can do depends on the device family:

| Family | Synthesis | Place and route, bitstream |
| --- | --- | --- |
| iCE40, ECP5 | Yosys | nextpnr, icepack or ecppack |
| Artix-7, Spartan-7 | Yosys | nextpnr-xilinx and the X-Ray tools, when `OPENXC7` and `XRAY_DB` are set |
| Spartan-6, Gowin, Intel and others | Yosys | None. The flow stops at the netlist; use the exported constraints in the vendor's tool. |

![The cells the design uses](assets/docs-images-resources.png)

### Debug

One design runs on one of two targets. The switch in the toolbar chooses the **Emulator** or the **Hardware**.
**Launch** (or **F5**) builds the design, then starts the emulator or loads the device. Switching the target
while a session runs moves the design to the other target.

| | Emulator | Hardware |
| --- | --- | --- |
| What runs | A model of the design: the built image decoded back to logic, else the synthesised netlist, else the generated HDL | The built bitstream, loaded with openFPGALoader |
| Pins | Read and driven directly | Through the debug probe |
| Waves | Recorded from the launch on | None |
| Time | Simulated, in steps (**Step ns**) | Real |

A session has four tabs:

- **Pins**: the inputs and outputs with their live values. Drive an input from here.
- **SPI**: an SPI master on four pins of the design (clock, MOSI, MISO, chip select; mode 0 to 3; 1 to 32
  bits). Type a frame in hexadecimal, send it and read the answer.
- **Waves**: press **Read waves** to load what the emulator recorded so far.
- **Launch log**: what was built, which model runs, and any problem.

For the hardware target, choose a **Cable** or a **Board** that openFPGALoader knows. **Scan** lists the cables
and serial ports that are plugged in. Tick **Write the configuration flash** to keep the image after power off;
otherwise it is loaded into the device's memory and is gone after a power cycle.

To see and drive pins on the real device, tick **Add the debug probe to the design**. The probe is a small
serial bridge that is generated around the top unit. It needs a clock constraint and two pins, `dbg_rx` and
`dbg_tx`, assigned in **Pins**, and the **Probe serial port** with its **Baud** rate (115200 by default).
Without the probe the device runs the design, but its pins cannot be read from the PC.

!!! warning
    The hardware target was checked in simulation only. No board was programmed during development. The probe's
    serial link works on Linux and macOS, not on Windows. See the limits in the [feature matrix](feature-matrix.md).

## Menus

| Menu | Entry | What it does |
| --- | --- | --- |
| **File** | New project | Starts an empty project named `untitled` |
| | Open demonstration project | Opens the built-in `demo-soc` |
| | Open… | Lists the projects saved in the data folder of the server |
| | Save | Saves the project to the path in the **File** field of the toolbar |
| | Download project file | Saves the `.ohdl.json` through the browser |
| | Import HDL files… | Reads Verilog, SystemVerilog and VHDL files into components |
| | Import vendor project… | Reads a Vivado, ISE, Quartus Prime, Diamond or Radiant project |
| | Export for a vendor's tool… | Writes a .zip for one of the same five tools |
| | Import or export IP-XACT… | Opens the **Library** workspace |
| | Write generated files | Writes all generated files into the project folder |
| **Edit** | Undo, Redo | Takes a change back, or makes it again |
| | New component | Adds a component and opens it |
| | Make the open component the top | Makes it the top unit of the project |
| **View** | Open or close the navigator, the properties, the messages | Shows or hides a pane |
| | Editor only | Closes all panes, or brings them back |
| | Reset all pane sizes | Forgets the remembered sizes |
| | Dark theme, Light theme | Changes the colours |
| **Processing** | Check design integrity | Opens the messages and counts errors, warnings and notes |
| | Generate HDL, Simulate, Compile | Open the workspaces **HDL**, **Simulation**, **Build** |
| | Start debugging (F5) | Opens **Debug** and launches a session |

Right-click a component in the navigator for its own menu: open the design, ports and interfaces, memory map,
show its HDL, make it the top, duplicate, copy name, delete.

## Keys

| Key | What it does |
| --- | --- |
| Ctrl+S | Save the project |
| Ctrl+Z | Undo |
| Ctrl+Shift+Z or Ctrl+Y | Redo |
| Ctrl+B | Open or close the navigator |
| Ctrl+Alt+B | Open or close the properties |
| Ctrl+J | Open or close the messages |
| F5 | Start debugging |
| Escape | Close an open menu |

## Saving

- The browser keeps the project you are working on, so a reload brings it back.
- **Save** stores it on the server as `<name>/project.ohdl.json` in the data folder. You can change the path in
  the **File** field of the toolbar.
- Lint runs after each save when the **on save** button in the messages pane is on. It checks the generated
  sources with Verilator and GHDL: widths, latches, unused and undriven signals.

## Projects of the FPGA makers' tools

**File > Import vendor project…** reads a project folder, or a .zip of it.

| Tool | Project file | Constraints |
| --- | --- | --- |
| Xilinx Vivado | `.xpr`, or a script | `.xdc`, `.sdc` |
| Xilinx ISE | `.xise`, or an xtclsh script | `.ucf` |
| Intel Quartus Prime | `.qsf` with its `.qip` files | `.qsf`, `.sdc` |
| Lattice Diamond | `.ldf`, or a script | `.lpf` |
| Lattice Radiant | `.rdf`, or a script | `.pdc`, `.sdc` |

Choose the folder that also holds the sources: a project often names files outside its own folder. The dialog
shows the device, the top, the sources, the pins and the clocks. It also lists what it could not read: IP cores,
block designs, schematics and memory contents.

**File > Export for a vendor's tool…** writes a .zip for one of the same tools. Quartus opens the `.qpf` in it.
For the others, the .zip holds a script that makes the project, and a `README.txt` that says how to run it.

To move a design to another maker, give the order code of the new part in the export dialog. Pin locations are
left out, because they belong to the old part. Primitives of the old maker (clock buffers, PLLs, memories) are
listed for you to replace.

## The address line

Two query parameters choose the first view when the page opens:

| Parameter | Values | Example |
| --- | --- | --- |
| `workspace` | The name of a workspace, as in the rail | `http://localhost:4310/?workspace=Build` |
| `theme` | `light` or `dark` | `http://localhost:4310/?theme=dark` |

## The VS Code extension

The folder `apps/vscode` holds an extension for Visual Studio Code. It gives a diagram editor for `.ohdl.json`
files, a hierarchy view, import of HDL files and jumps between diagram and source. Build the package with:

```bash
pnpm vscode:package
```

Its own guide is `apps/vscode/README.md`.

## Inside embeddyn

In embeddyn, the Lab shows OpenHDL Designer in its **HDL** workspace. The Lab starts the built server on a free
port and shows it in a frame. From there a project can be used as the FPGA of an emulated board. The embeddyn
documentation describes this integration.
