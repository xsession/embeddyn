# Integrated tools

embeddyn emulates firmware, electronics and mechanics together; the tools on these pages cover the rest of a
product's engineering around that core: the pinout, the FPGA, the harness, the enclosure and its thermal design,
the operator's screens, and the probes that reach real hardware. Each is a separate project carried as a Git
submodule under `externals/`, runs as a program of its own, and is shown or driven by a workspace of the
[Lab](../reference/lab.md).

```mermaid
flowchart TB
  subgraph Lab[embeddyn Lab]
    PINS[Pins]
    HDL[HDL]
    HAR[Harness]
    MECH[Mechanical]
    UI[UI]
    ST[States]
    EMU[Emulation]
    PRB[Debug probe]
    LDR[FPGA loader]
    BEN[Bench]
    COM[Computer]
  end
  PINS --- PC[pin_configurator]
  HDL --- OH[openhdl-designer]
  OH -- hardware target --> OFL[openFPGALoader]
  OH -- emulator target --> FE[fpga_emulator]
  FE --- RN
  PC -- FPGA bring-up --> OFL
  HAR --- RC[route_core]
  MECH --- SC[solidcraft]
  SC -- runs --> CFD[cfd-solve companion]
  UI --- AUI[astro_ui_designer]
  EMU --- OCD[openocd]
  PRB --- OCD
  LDR --- OFL
  OCD --- CD[cortex-debug and debug views]
  EMU --- RN[renode]
  ST --- CH[chsm]
  BEN --- PY[pyontrust]
  COM --- SM[system_monitor]
```

| Tool | Submodule | Lab workspace | What it is for | Runs on |
|---|---|---|---|---|
| [Pin configurator](pin-configurator.md) | `externals/pin_configurator` | Pins | pin assignment, Zephyr overlays, SysConfig, clock trees, CANopen, FPGA bring-up | Python (Flask) |
| [OpenHDL Designer](openhdl-designer.md) | `externals/openhdl-designer` | HDL | FPGA design: components, registers, HDL generation, simulation, build, debug on emulator or hardware | Node 20+ |
| [openFPGALoader](openfpgaloader.md) | `externals/openFPGALoader` | FPGA loader (also used by HDL and Pins) | programming FPGAs over JTAG/SPI/DFU, flash, chain detection; the Control Center GUI | C++, TypeScript GUI |
| [FPGA emulator](fpga-emulator.md) | `externals/renode/tools/fpga_emulator` (inside Renode) | HDL (Debug → Emulator) | FPGA configuration images decoded back to logic and run in Renode: iCE40, ECP5, 7-series, Zynq PL, Spartan-6, Virtex-II/4, Gowin; Arria 10 SoC (designs synthesised to atoms, beside the emulated HPS) | Python, Verilator |
| [RouteCore](routecore.md) | `externals/route_core` | Harness | wiring harnesses: connectors, cables, routing, design rules, manufacturing exports | Node 22.5+ |
| [SolidCraft](solidcraft.md) | `externals/solidcraft` | Mechanical | parametric 3-D CAD; exports to MuJoCo, Webots, FEM | Rust |
| [SolidCraft Multiphysics](solidcraft-multiphysics.md) | (same) | Mechanical | airflow, heat, natural convection, dust, acoustics, vibration modes, optics, X-ray scintillators, ionic wind and more in the design | Rust + `cfd-solve` |
| [Universal UI Designer](ui-designer.md) | `externals/astro_ui_designer` | UI | operator panels and display screens (web, Qt, Python, LVGL) | Node 22+ |
| [System Monitor](system-monitor.md) | `externals/system_monitor` | Computer | sensors, health, drivers and stability tests of the computer itself | Rust, to build it |
| [CHSM](chsm.md) | `externals/chsm` | States | hierarchical state machines: drawing and linear view, checks, simulation, code in ten languages, live view, cortex-debug | Python |
| [OpenOCD](openocd.md) | `externals/openocd` (with its own submodules) | Debug probe; Emulation for debug launches | hardware debug and programming, TI C2000/MSPM0, Microchip PICkit/ICD, dsPIC30F, AVR8; OpenOCD Studio GUI | C, TypeScript GUI |
| [Test bench](pyontrust.md) | `externals/pyontrust` | Bench | measuring real boards: power, oscilloscope, CAN, cameras; test profiles with limits; results beside the emulated runs | Python (Flask) |

Renode, the emulator itself, is the `externals/renode` submodule; see [Build Renode with custom
cores](../guides/build-renode.md) and the [Renode adapter](../reference/renode.md).

## Where each tool's manual is

Each tool is a project of its own and documents itself in its own repository. This site fetches those pages and shows
them in the menu on the left, under the tool's name; the page called *In embeddyn* says only how embeddyn starts the
tool and what passes between them. See [Fetch the tools' own documentation](../guides/docs.md#fetch-the-tools-own-documentation).

![Where a tool's documentation lives](../diagrams/service-docs.drawio.svg)

| Tool | Its own manual starts at | The Lab tab |
|---|---|---|
| Pin configurator | [Getting started](../services/pin_configurator/getting-started.md) | [Pins](../lab/pins.md) |
| CHSM | [Getting started](../services/chsm/getting-started.md) | [States](../lab/states.md) |
| OpenOCD and OpenOCD Studio | [From probe to debug](../services/openocd/studio-getting-started.md) | [Debug probe](../lab/probe.md) |
| OpenHDL Designer | [Getting started](../services/openhdl-designer/getting-started.md) | [HDL](../lab/hdl.md) |
| openFPGALoader | [Overview](../services/openFPGALoader/index.md) | [FPGA loader](../lab/loader.md) |
| SolidCraft | [Overview](../services/solidcraft/overview.md) | [Mechanical](../lab/mechanical.md) |
| RouteCore | [User guide](../services/route_core/user-guide.md) | [Harness](../lab/harness.md) |
| Universal UI Designer | [Overview](../services/astro_ui_designer/index.md) | [UI](../lab/uidesign.md) |
| Test bench (pyontrust) | [Overview](../services/pyontrust/index.md) | [Bench](../lab/bench.md) |
| System Monitor | [Overview](../services/system_monitor/index.md) | [Computer](../lab/computer.md) |
| Renode (the embeddyn fork) | [Overview](../services/renode/index.md) | [Emulation](../lab/emulation.md) |

## Fetching them

The submodules are optional: each Lab workspace says what it is missing and works without the others.

```bash
git submodule update --init externals/pin_configurator externals/chsm            # only the ones you need
git submodule update --init --recursive externals/openocd                        # OpenOCD with its submodules
```

or through the bootstrap, which also records the exact revision in `embeddyn.lock.json`:

```bash
python bootstrap.py sync openocd openFPGALoader
```

All of them are in the `tools` group of `embeddyn.yml`. `externals/solidcraft` is declared shallow, as it is large.
See [Bootstrap and dependency versioning](../BOOTSTRAP_AND_DEPENDENCY_VERSIONING.md) for `sync`, `update` and how a
new submodule revision is qualified and committed.

## Common pattern

Every tool is a separate program; the Lab never links it in.

- **Web tools** (pin configurator, OpenHDL Designer, RouteCore, UI designer, OpenOCD Studio, openFPGALoader
  Control Center, the test bench) are started with the Lab (`EMBEDDYN_AUTOSTART_SERVICES=0` or `--no-services` turns that off), as child processes on a free localhost port and shown in the workspace's
  frame; they stop with the Lab. Each has a `…_HOME` variable naming its checkout (`OPENOCD_GUI_HOME` and
  `OPENFPGALOADER_GUI_HOME` for the two programmer GUIs) and, for Node tools, a `…_NODE` variable naming the Node to
  use (`EMBEDDYN_NODE` for the two programmer GUIs, also a Lab setting).
- **Autostart.** The Lab starts all these web tools itself when it starts, from the command line, the desktop app,
  the VS Code extension and the local studio alike. A tool that is missing or not built is only noted, and the Lab
  opens regardless. `EMBEDDYN_AUTOSTART_SERVICES=0`, `embeddyn mechatronics gui --no-services` or the Lab setting
  *Running → Start workspace services with the Lab* turns this off. Each workspace's Start button remains for a tool
  that was stopped or not started.
- **SolidCraft** has its own native window; the Lab reads designs through `solidcraft-cli` and talks to an open
  window over its control channel.
- **OpenOCD and openFPGALoader** are also command-line programs, run for a session or an operation. `openocd`
  comes from `OPENOCD_BIN`, the path, or the prebuilt binary in the submodule's `artifacts/`; its Tcl scripts from
  `OPENOCD_SCRIPTS`, else the submodule's `tcl`. `openFPGALoader` comes from `OPENFPGALOADER_EXECUTABLE`, the GUI's
  `runtime` folder, a build in the submodule, the OSS CAD Suite or the path.
- Their data stays out of the checkout, under `~/.local/share/embeddyn/<tool>/`.

## Links between the tools

**⇄ Connections** in the Lab's status bar lists what the open project has in each tool and how it stands, and starts,
stops or opens every tool.

| From | To | What goes over |
|---|---|---|
| schematic | Pins | a chip's signals and pins, as a [pin plan](../reference/lab.md#the-schematics-pins-and-the-pin-plan) |
| Pins | schematic | a pin moved in the plan (**use in schematic**) |
| HDL (Build → Flow summary) | FPGA loader | the programming file, and the part (Xilinx) or board: **Open in the FPGA loader** |
| schematic | Harness | connectors, wires and the parts list ([Harness](../reference/lab.md#harness-workspace)) |
| RouteCore | schematic, Pins, HDL, Mechanical, UI | a component's **Links** |

A framed tool sends a link as a message to the Lab:

```js
window.parent.postMessage({ type: 'embeddyn:link', link: { ws: 'loader', file: '/abs/design.bit', part: 'xc7a35tcsg324' } }, '*');
```

| `ws` | Fields |
|---|---|
| `design` | `node` |
| `pins` | `node`, `pin` |
| `hdl` | `project` (its file under `OPENHDL_DATA`) |
| `loader` | `file`, `part`, `board` |
| `harness` | `node`, `connector` |

The Lab takes it only from the window and the address of a tool it started itself. A link opens and selects: it
does not program a device, write a file or change the project.

## Updating a tool

A submodule points at one commit. To take a newer one:

```bash
cd externals/route_core && git fetch && git checkout <commit> && cd -
git add externals/route_core          # and embeddyn.lock.json, when the bootstrap tracks it
```

Each tool keeps its own documentation in its submodule (the pages here name where); the pages in this section
describe what embeddyn uses and how, and are kept in step with those.
