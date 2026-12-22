# How-to guides

Short, task-oriented recipes. They assume you have done the first [tutorials](../tutorials/index.md).

| Guide | When you want to… |
|---|---|
| [Write a Python plant](python-plant.md) | model a mechanism, sensor or thermal mass the built-in plants don't cover |
| [Add an SPI sensor model](spi-device.md) | let real firmware talk to a sensor embeddyn doesn't model yet |
| [Bind firmware variables](firmware-bindings.md) | read firmware telemetry from RAM or inject calibration values |
| [Run many simulations in parallel](parallel-runs.md) | speed up tuning and tolerance analysis, with or without Renode |
| [One system across servers and GPUs](cluster.md) | split one large co-simulation over gRPC nodes and their GPUs, GPU ensembles of thousands of plants |
| [Build Renode with custom cores](build-renode.md) | build the xsession Renode fork that embeddyn is tested with |
| [Debug emulated firmware with cortex-debug](debug-firmware-cortex-debug.md) | source-level breakpoints and stepping in the emulation, no hardware |
| [Agent kit: full MCU emulation with Hermes](agent-kit-mcu-emulation.md) | skills and an MCP server that let a Hermes agent (27B-class model) repeat the full-MCU emulation workflow |
| [Emulate a real product end to end](emulate-a-product.md) | turn an existing board set (physics, electronics, firmware, buses) into a verified emulation; worked example: SPECT body contour |
| [An FPGA beside an MCU on SPI](fpga-mcu-spi.md) | design and debug a Spartan-6 SPI slave, then run it as a model next to real F28069 firmware (with video) |
| [A processor inside the FPGA](soft-mcu-in-fpga.md) | put a RISC-V processor into an Artix-7, run C firmware on it and type to it over its serial port |
| [Mechanical design and physical simulation](mechanical-multiphysics.md) | draw parts in SolidCraft, run flow and heat studies, export to MuJoCo, Webots and field solvers |
| [Build a circuit on a breadboard](breadboard.md) | build and run a circuit in 3-D: parts, wires, meter, scope, and what happens when a part gets too much |
| [Analyse a circuit](circuit-analysis.md) | transient, AC, DC and noise runs with steps, tolerances, measurements and waveforms, as in LTspice; LTspice drawings |
| [Light shows on addressable LEDs](leds.md) | effects, segments, presets and playlists on a LED chain, matrix panels and their mechanics, export to Arduino and the firmware's frames in Renode |
| [Check a design against rules](design-rules.md) | the design rule check: wrong connections, parts and boards that collide, your own rules, waivers, in the Lab and in a build |
| [Bring your own board into the Lab](your-own-board.md) | draw or import a development or production board (KiCad, CubeMX, photo) with its LEDs, buttons, displays and actuators, and run its firmware |
| [Import a board project](import-a-board.md) | turn a KiCad + STM32CubeMX/CubeIDE project into an emulated board with its own firmware, sensors driven by a motion plant, and a report |
| [Export a KiCad schematic to SPICE](kicad.md) | simulate your board's analog circuit in the loop |
| [Rebuild these docs and figures](docs.md) | regenerate images from fresh runs and preview the site |
