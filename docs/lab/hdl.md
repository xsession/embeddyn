# HDL

Design the FPGA of your product, then make that design the FPGA of the emulated board.

| | |
|---|---|
| **Open it** | the **HDL** button of the activity bar (no keyboard shortcut) |
| **Needs** | the `externals/openhdl-designer` submodule, built once (the Lab does that itself at the first start), and Node 20 or newer. Simulation and the build flow use Yosys, nextpnr and Verilator from the path or from `OSS_CAD_SUITE_ROOT` |
| **Works on** | the designer's projects in `~/.local/share/embeddyn/openhdl` (`OPENHDL_DATA`); **⇢ Use in the Lab** writes into `emulation/` next to your Lab project |

![The HDL workspace: OpenHDL Designer with a design's block diagram](../images/lab-hdl.png)

This tab is a frame around another program: [OpenHDL Designer](../tools/openhdl-designer.md). The Lab starts it as
a child process on this computer and stops it when the Lab stops. Everything inside the frame is the designer's own
and is described on its tool page. This page is about what the Lab adds around it.

## When to use it

- Your board has an FPGA next to the microcontroller and the firmware has to talk to it.
- You want to see registers, a block diagram and waves of the FPGA design without leaving the Lab.
- You want the emulated board to run *your* HDL, not a placeholder.

## Your first five minutes

The example is the SPI bridge that ships with the designer:
`externals/openhdl-designer/examples/spartan6-spi-bridge/project.ohdl.json`.

1. Open the Lab and click **HDL**. The pill beside the title says `running`, `stopped`, `setup needed` or
   `not found`. With `setup needed`, the side panel says what is missing.
2. If it says `stopped`, press **▶ Start**. The designer appears in the frame.
3. Press **Setup**. The side panel shows where the designer keeps its projects. Copy the example's
   `project.ohdl.json` to `spartan6-spi-bridge/project.ohdl.json` in that folder.
4. Choose the project in the **Project** list of the toolbar. The designer opens it. Pick **Component** in
   **Open in** to start on the unit's ports, or **HDL** to start on its Verilog.
5. Press **⇢ Use in the Lab**. From now on, an FPGA dev board (F28069M + Spartan-6) that you drop on the schematic
   carries this design. The model is compiled with Verilator at the first run.

The guide [An FPGA beside an MCU on SPI](../guides/fpga-mcu-spi.md) continues from here to firmware that reads the
FPGA's registers.

## What is on the screen

| Control | What it does |
|---|---|
| the pill and version | whether the designer runs, and which version it is |
| **Open in** | the view the designer opens in: Design, Library, Component, Memory, Pins, HDL, Simulation, Build, Debug or Project |
| **Project** | a project saved in the designer; choosing one opens it in the frame |
| **⇢ Use in the Lab** | makes this project the FPGA of the FPGA boards you drop on the schematic. Save the project in the designer first |
| **Setup** | shows or hides the setup panel: source, Node, projects folder and the process output |
| **Check again** | looks for the designer, Node and its build again |
| **▶ Start**, **■ Stop** | start and stop the designer |
| **⟳** | reloads the designer's page |
| **⧉ Window** | opens the designer in a browser window of its own |

## From a unit to a bitstream, with pictures

The bar at the left of the designer is the way of a design. The pictures show its example *demo-soc*: a boot
sequencer, a timer with registers, and an LED counter.

**Component**: what a unit is seen from outside, with its parameters, ports, bus interfaces and registers. The box
*Integrity* checks them against each other.

![The component page](../images/lab/hdl-component.png)

**Memory**: which master reaches which registers at which address, down to the bits. The Verilog, the C header and
the documentation of the registers come from this page, so they cannot differ.

![The register map of the timer](../images/lab/hdl-memory.png)

**Pins**: choose a signal, then a ball of the package. Clocks get their period here. **Export** writes the
constraint file of the tool chain (`.pcf`, `.lpf`, `.xdc`, `.ucf`, `.qsf`).

![The pin plan of the iCE40 HX8K](../images/lab/hdl-pins.png)

**HDL**: the generated sources and your own, side by side.

![Generated SystemVerilog](../images/lab/hdl-hdl.png)

**Simulation**: **Compile and run** makes a testbench, runs it in Icarus Verilog or Verilator, and shows the
waves.

![Compiling, running and looking at the waves](../images/lab/hdl-simulate.gif)

Afterwards, double-click a signal under **Objects** to add it to the waves.

![The wave window after the run](../images/lab/hdl-simulation.png)

**Build**: synthesis, place and route and the bitstream with the open tools. **Flow summary** has the used cells
and the highest clock against the one you asked for; **Resource usage** shows where the cells went.

![A finished build: 55 of 7680 cells, 197 MHz where 12 were asked for](../images/lab/hdl-build.png)

![The cells of the design by type](../images/lab/hdl-resources.png)

**Open in the FPGA loader** takes the bitstream to the [next tab](loader.md).

## How it connects to the rest

- **To the schematic.** **⇢ Use in the Lab** fetches the project and its generated HDL from the designer and writes
  them, with a model description, into `emulation/` next to your project. The emulated firmware then talks to the
  FPGA model. Build and wire the system in [Design](design.md).
- **To the debugger.** The [FPGA debug](fpga-debug.md) tab holds the emulated design at a clock and shows its signals.
- **To the FPGA loader.** After a build that made a programming file, the designer's **Open in the FPGA loader**
  shows that file in the [FPGA loader](loader.md) tab. It does not program anything by itself.
- **To the pins.** The designer's pin planner is the FPGA pins page of the pin configurator, the tool behind the
  [Pins](pins.md) tab.
- **Without the GUI.** `GET /api/hdl`, `POST /api/hdl/start` and `POST /api/hdl/stop` do what the buttons do.

## Go deeper

- [HDL workspace](../reference/lab.md#hdl-workspace) in the Lab reference: variables, API, lint and clock crossings.
- [OpenHDL Designer](../tools/openhdl-designer.md): the tool's own views, its limits and how to build it.
- [FPGA emulator](../tools/fpga-emulator.md): how a built bitstream runs as a model.
- Guide: [An FPGA beside an MCU on SPI](../guides/fpga-mcu-spi.md).
- [Lecture 11: FPGA and HDL co-emulation](../lectures/11-fpga/index.md).
