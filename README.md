# embeddyn

Copyright (c) 2023 [Antmicro](https://www.antmicro.com) and the embeddyn contributors

> embeddyn grew out of Antmicro's Visual System Designer and keeps its original copyright and licence notices.

**Emulate, test and tune a whole embedded system — the real firmware, the electronics around it and the mechanism it
moves — in one deterministic co-simulation.**

![The embeddyn Lab running a firmware-in-the-loop RC-servo bench](docs/images/lab-instruments.png)

embeddyn runs each part of a product in the simulator that suits it and keeps them in step:

| Domain | Simulator | What you get |
|---|---|---|
| Firmware | [Renode](https://renode.io): your unmodified ELF on an emulated MCU | the real control code with its timers, PWM, ADC, UART, CAN, SPI and I²C drivers |
| Electronics | ngspice, Python circuit models, FMUs | switching bridges with real ripple, supply sag, sensor front ends |
| Mechanics | MuJoCo, Python plants, FMUs, Webots | gears with backlash, friction, joints, gravity, contacts |
| Thermal, environment | Python plants, FMUs, recorded data | winding heating, derating, ambient profiles |

On top of a run it **measures**, **tunes** (Nelder–Mead, CMA-ES), computes **yield and sensitivity** under component
tolerances, **estimates** parameters from bench recordings, **verifies** the model and **injects faults** that the
real firmware sees. The **Lab** is the same thing in the browser: twenty-seven tabs from schematic and instruments to pins,
FPGA, harness, CAD, state machines, RF design, debug probes and a bench for the real board.

![One project file, every domain in step, one run to analyse](docs/diagrams/overview.drawio.svg)

## Try it in five minutes

```bash
git clone https://github.com/xsession/embeddyn.git && cd embeddyn
./run.sh                    # Linux, macOS (Windows: .\run.bat): sets up .venv on the first run, opens the Lab
```

The Lab opens at `http://127.0.0.1:8710`. Or on the command line, with nothing but the Python package:

```bash
python -m venv .venv && . .venv/bin/activate && pip install -e .
embeddyn mechatronics run examples/mechatronics/dc-motor.yaml --mock -o dc-motor.csv
embeddyn lab examples/mechatronics/rc-servo-lab.yaml --open
```

`--mock` replaces every simulator by a built-in model, so the examples run before Renode, ngspice or MuJoCo are
installed. Then follow [Your first simulation](docs/getting-started/first-simulation.md).

## Documentation

The documentation is a site built from [`docs/`](docs/index.md) (`pip install -e ".[docs]"`, then `mkdocs serve`).

| I want to… | Go to |
|---|---|
| install it and run something | [Start here](docs/getting-started/index.md) |
| learn it step by step | [fourteen tutorials in four stages](docs/tutorials/index.md), [video tutorials](docs/embeddyn-tutorial/index.md), [a lecture series with homework](docs/lectures/index.md) |
| find the path for my job | [Choose your learning path](docs/getting-started/learning-paths.md) |
| know what a Lab tab is for | [The Lab, tab by tab](docs/lab/index.md) |
| solve one task | [How-to guides](docs/guides/index.md) |
| understand how it works | [How it works](docs/theory/index.md) |
| look something up | [Reference](docs/reference/index.md), [glossary](docs/getting-started/glossary.md) |
| use one of the integrated tools | [Tools](docs/tools/index.md): each tool's own manual, fetched from its repository |
| run it for a team, on a server, with real hardware | [Platform](docs/user/README.md) |
| contribute | [CONTRIBUTING.md](CONTRIBUTING.md), [contributor guide](docs/contributing/README.md), [roadmap](docs/project/roadmap.md) |

Every plot in the docs comes from a real run of `examples/mechatronics/`, and every Lab picture from the running Lab
([how the docs are built](docs/guides/docs.md)).

## Install

| Way | Command |
|---|---|
| this checkout, with only [the modules you tick](docs/getting-started/modules.md) | `./install.sh` (Linux, macOS) / `install.cmd` (Windows) |
| the same without questions | `./install-linux.sh`, `./install-macos.sh` / `.\install-windows.bat` |
| the desktop app from the latest release | `./install-linux.sh --release` / `.\install-windows.ps1 -Release` |
| the desktop app (Electron) from this checkout | `./starter-electron.sh` (`--packager` builds its installers) |
| the VS Code extension: the Lab in an editor tab | `bash build-vscode-extension.sh` / `.\build-vscode-extension.bat` |
| the Lab as a service or container, with an access token | `installers/server/`, `docker compose up -d` |
| the outside tools (Renode, OpenOCD, GDB, Arm toolchain, Node.js) | `embeddyn services install` |
| a full engineering workstation with pinned dependencies | `python3 bootstrap.py bootstrap --profile full` |

Details: [Installation](docs/getting-started/installation.md), [standalone program](docs/getting-started/standalone.md),
[deployment](docs/DEPLOYMENT_LOCAL.md), [bootstrap and dependency versioning](docs/BOOTSTRAP_AND_DEPENDENCY_VERSIONING.md).

## The tools inside

Each of these is a project of its own, carried as a submodule under `externals/`, documented in its own repository and
shown by a tab of the Lab. None is required; a tab says what it is missing.

| Tool | Lab tab | For |
|---|---|---|
| pin_configurator | Pins | pin assignment, Zephyr overlays, clock trees, firmware projects |
| openhdl-designer, openFPGALoader, the FPGA emulator | HDL, FPGA loader | FPGA design, simulation, build, load, emulation beside an MCU |
| route_core | Harness | wiring harnesses and their manufacturing files |
| solidcraft | Mechanical | parametric 3-D CAD and multiphysics studies |
| astro_ui_designer | UI | operator panels and display screens |
| chsm | States | hierarchical state machines, code in ten languages |
| openocd | Debug probe | flashing and debugging real chips |
| pyontrust | Bench | measuring the real board beside the emulated one |
| system_monitor | Computer | temperatures, load, disk space, health and stability tests of the computer the simulations run on |
| renode | Emulation | the emulator itself, with embeddyn's extra cores and peripherals |

```bash
git submodule update --init externals/pin_configurator externals/chsm     # only the ones you need
```

## More than co-simulation

* **RF / EMC**: design filters, matching networks and amplifiers with goals, optimisation and yield; antenna seeds
  and openEMS models; Touchstone analysis; noise spectra against limit lines.
  [Tutorial](docs/tutorials/rf-filter.md) · [workflow](docs/user/RF_EMC.md)
* **Boards from what you have**: KiCad and CubeMX projects, Gerber files, photos or a printed schematic become boards
  that run their firmware in 2-D and exact 3-D. [Guides](docs/guides/index.md)
* **Scale**: parallel runs, one system across servers and GPUs, distributed experiments, HIL and digital twin.
  [Platform](docs/user/MECHATRONICS.md)
* **The classic designer**: Zephyr boards and applications from a block diagram, the workflow this project started
  with. [Page](docs/user/CLASSIC_DESIGNER.md)

## Licence

Published under the [Apache-2.0](LICENSE) licence. The integrated tools have their own licences, stated in their
repositories.

> embeddyn is an engineering simulator, not a safety case. Validate models against measurements before you use
> results for thermal, current, force, lifetime or human-safety decisions.
