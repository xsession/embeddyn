# How-to guides

A guide solves **one task** for somebody who knows the basics. It assumes you did stage 1 of the
[tutorials](../tutorials/index.md). Find your task by topic.

## Models and plants

| Guide | When you want to… |
|---|---|
| [Write a Python plant](python-plant.md) | model a mechanism, sensor or thermal mass the built-in plants do not cover |
| [Add an SPI sensor model](spi-device.md) | let real firmware talk to a sensor embeddyn does not model yet |
| [Mechanical design and physical simulation](mechanical-multiphysics.md) | draw parts in SolidCraft, run flow and heat studies, export to MuJoCo, Webots and field solvers |

## Firmware and debugging

| Guide | When you want to… |
|---|---|
| [Bind firmware variables](firmware-bindings.md) | read firmware telemetry from RAM or inject calibration values |
| [Debug emulated firmware with cortex-debug](debug-firmware-cortex-debug.md) | set source-level breakpoints and step in the emulation, with no hardware |
| [Emulate a UART network of many MCUs](uart-network.md) | run one firmware on a hundred nodes, watch the line, deploy to every node |
| [Build Renode with custom cores](build-renode.md) | build the Renode fork that embeddyn is tested with |

## Boards and parts

| Guide | When you want to… |
|---|---|
| [Dev boards in the Lab](dev-boards.md) | place a known development board and run its demo firmware |
| [Your own board in the Lab](your-own-board.md) | draw or import a board (KiCad, CubeMX, photo) with its LEDs, buttons, displays and actuators |
| [Import a board project (KiCad + CubeMX)](import-a-board.md) | turn a KiCad and STM32CubeMX project into an emulated board with its own firmware |
| [A private library for your company](private-library.md) | keep your own parts and boards outside the public tree |
| [Light shows on addressable LEDs](leds.md) | make effects, presets and playlists for LED chains and matrices, and export them |

## Circuits

| Guide | When you want to… |
|---|---|
| [Build a circuit on a breadboard](breadboard.md) | build and run a circuit in 3-D: parts, wires, meter, scope |
| [Analyse a circuit](circuit-analysis.md) | do transient, AC, DC and noise runs with steps, tolerances and measurements |
| [Export a KiCad schematic to SPICE](kicad.md) | simulate your board's analog circuit in the loop |
| [Check a design against rules](design-rules.md) | find wrong connections and colliding parts, write your own rules and waivers |

## FPGA

| Guide | When you want to… |
|---|---|
| [An FPGA beside an MCU on SPI](fpga-mcu-spi.md) | design and debug a Spartan-6 SPI slave, then run it next to real F28069 firmware (with video) |
| [A processor inside the FPGA](soft-mcu-in-fpga.md) | put a RISC-V processor into an Artix-7 and run C firmware on it |

## From an existing product

| Guide | When you want to… |
|---|---|
| [Emulate a real product end to end](emulate-a-product.md) | turn an existing board set into a verified emulation; worked example: a SPECT body contour |
| [Reverse engineer a board from photos](pcb-photo.md) | rebuild a board from pictures of its two sides |
| [Read a board from its manufacturing files](pcb-files.md) | rebuild a board, exact in 3-D, from Gerber and assembly files |
| [Import a printed schematic](schematic-scan.md) | turn a scanned schematic into a project |

## Scale and automation

| Guide | When you want to… |
|---|---|
| [Run many simulations in parallel](parallel-runs.md) | speed up tuning and tolerance analysis, with or without Renode |
| [One system across servers and GPUs](cluster.md) | split one large co-simulation over machines; run thousands of plants on a GPU |
| [Agent kit: full MCU emulation with Hermes](agent-kit-mcu-emulation.md) | let an AI agent repeat the full-MCU emulation workflow with skills and an MCP server |
| [Rebuild these docs and figures](docs.md) | regenerate the figures from fresh runs, fetch the tools' documentation and preview the site |

!!! note "Not here?"
    A task that belongs to one Lab tab is on that tab's page: see [The Lab, tab by tab](../lab/index.md). A task
    inside one of the integrated tools is in that tool's own manual under [Tools](../tools/index.md).
