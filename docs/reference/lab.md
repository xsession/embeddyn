# embeddyn Lab: the interactive GUI

The Lab is a browser GUI for building and running mechatronic co-simulations,
using the same project files as the CLI. Its parts come from four places:

| Inspiration | What the Lab takes from it |
|---|---|
| Proteus (schematic capture + virtual instruments) | parts with pins, wires, scopes, meters and logic analysers wired onto the schematic |
| Fritzing (breadboard view) | ngspice circuits drawn as prototypes on a solderless breadboard, with parts, jumpers and supply modules |
| Webots (robot simulator) | a 3-D view of the mechanism that moves with the simulation |
| velxio-style emulators | a parts library, run/stop toolbar and live controls next to real firmware emulation |
| embeddyn | the co-simulation engine underneath (Renode, ngspice, Webots, FMU, python plants, replay) |

No code is taken from these tools; velxio is AGPL. The Lab is plain HTML and
JavaScript with no build step and no CDN, served by Python's standard library.
It needs nothing beyond embeddyn's own dependencies.

```bash
embeddyn lab examples/mechatronics/rc-servo-lab.yaml --open
# = embeddyn mechatronics gui [project.yaml] [--port 8710] [--host 127.0.0.1]
# another --host needs --allow-remote and an access token (see the deployment guide)
```

To use Renode parts, start the Lab with `RENODE_BIN` set (see [RENODE.md](renode.md)),
or tick **mock hardware** to replace firmware, electrical and mechanical backends with
the built-in mocks.

## Screen layout

```text
┌ ◈ embeddyn Lab · WORKSPACE │ New · Open ▾ · Save · Save as · YAML · Check │ ▶ Run ❚❚ ■ · mock · real-time × │ t · status ┐
├──┬─ parts library ┬─ Schematic │ Breadboard │ Scan │ 3-D view │ Split ──┬ inspector ─────────────────┤
│◫ │ Dev boards     │                                                      │ project / part / wire      │
│∿ │ My parts       │   parts with pins, wires, live values on the pins    │ parameters, options,       │
│⌁ │ Electrical     │                                                      │ pins, transforms           │
│▣ │ Mechanical …   │                                                      │                            │
│▷ ├────────────────┴──────────────────────────────────────────────────────┴────────────────────────────┤
│☰ │ Instruments │ Console │ Metrics │ Analyzer       ⟲ replay ───── time cursor ───── follow · CSV       │
│＋│ [scope] [multimeter] [logic analyser] [gauge] [LED] [slider] [switch] …                              │
│≣ │                                                                                                      │
├──┴──────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ workspace · run state · t                       ● renode ● openocd ● gdb … · catalog 1968 · data folder   │
└─────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

The activity bar on the left switches **workspaces** (Alt+1 … Alt+9, Alt+0); the status bar shows the run, the tools
the Emulation workspace finds, the component catalog and the Studio data folder. The theme is dark, flat and dense
(12 px text, monospace for values, one amber accent for focus and selection), for long sessions at a workstation.

## Workspaces

| Workspace | What it does |
|---|---|
| **Design** | the schematic editor, breadboard, scan and 3-D views, inspector, instruments and analyzer (everything below) |
| **Monitor** | telemetry of an emulation session as a time plot, scope, bar plot, histogram, spectrum or logic view; live filter expression and filter pipeline; test injection |
| **RF / EMC** | microstrip patch seed from the stack-up, openEMS model export, Touchstone S11 / Smith chart / VSWR / bandwidth, tuning loop, FFT of waveforms or session channels with harmonic ladder and limit masks; noise-source hints from the open project |
| **Firmware RE** | ELF, Intel HEX, UF2 and raw images: summary, findings, sections, symbols, strings, disassembly, hex |
| **Emulation** | toolchain state; start and stop Renode, [OpenOCD](../tools/openocd.md) or native sessions with stored firmware, platform and script assets |
| **Catalog** | the component catalog: 500 displays, sensors and actuators (bus, tier, Renode class) 1,200 programming targets (the FPGAs, memory chips and microcontrollers that openFPGALoader and OpenOCD know) and the 397 parts of the [Arduino bench](#arduino-bench) with their 3-D shapes; library import; double-click a component to build a part from it, or open a programming target in its tool |
| **Builder** | the component builder (below) |
| **Pins** | the pin configurator (`externals/pin_configurator`): pin assignment, devicetree and `prj.conf`, clocks, peripherals, exports (below) |
| **HDL** | OpenHDL Designer (`externals/openhdl-designer`): components with bus interfaces and registers, designs, HDL generation, pin planner, simulation with waves, FPGA build flow (below) |
| **Harness** | RouteCore (`externals/route_core`): a wiring-harness editor; the schematic's parts and wires become a harness project. See [Harness workspace](#harness-workspace) |
| **Debug probe** | OpenOCD Studio (`externals/openocd/gui`): adapters, targets, flash, memory, registers, run control. See [Debug probe and FPGA loader workspaces](#debug-probe-and-fpga-loader-workspaces) |
| **FPGA loader** | openFPGALoader Control Center (`externals/openFPGALoader/gui`): programmers, chain detection, SRAM and flash loads. Same section |
| **Mechanical** | SolidCraft (`externals/solidcraft`): parametric 3-D CAD with assemblies and a Multiphysics workspace; designs, their mass and studies, exports for the other engines. See [Mechanical workspace](#mechanical-workspace) |
| **States** | CHSM (`externals/chsm`): state machines as a drawing and a linear statechart, with checks, simulation, code and a live view of the run. See [States workspace](#states-workspace) |
| **UI** | Universal UI Designer (`externals/astro_ui_designer`): a visual editor for operator panels and display screens. See [UI workspace](#ui-workspace) |
| **Logs** | session logs filtered by session, level, source and text; CSV export |
| **Settings** | Studio data folder, toolchain, downloads (Renode component models, catalog), keyboard |

These were the Local Studio's pages (`embeddyn.local`). The Lab serves their API itself under `/api/studio/...`
(`gui/studio.py`, same services and storage: `LocalStore`, `FirmwareAnalyzer`, `EmulationManager`, `TelemetryHub`,
`embeddyn.rf`), so no web framework is needed; the Studio starts on the first request. `embeddyn lab`, `run.sh`,
the installed `embeddyn-lab`, the desktop app, the service and the container all run the Lab
([deployment guide](../DEPLOYMENT_LOCAL.md)); `embeddyn studio run` still opens it too.

## Component builder

Make a reusable part without writing a model by hand:

1. Start from a template (linear sensor, first-order lag, integrator with limits, DC motor, heated body), from a
   catalog component (double-click it in **Catalog**: its bus gives the interface pins), or from **New**.
2. Give it input and output pins with units, parameters, **states** with their derivative (`d/dt = (u - x) / tau`)
   and an **equation** for each output. Expressions are arithmetic over the pins, parameters, states and `t` with
   `sin cos tan atan2 sqrt exp log abs min max clamp sign step` and `a if cond else b`; anything else is refused.
3. **Test** (Ctrl+Enter) runs the part alone with the inputs held (RK4) and plots its outputs; the symbol preview
   shows it as the schematic will.
4. **Save part** (Ctrl+S) writes `<id>.json` (the spec) and `<id>.py` (a plant class) to the parts folder
   (`$EMBEDDYN_PARTS_DIR`, else `parts/` in the Studio data folder). The part appears at once under its category
   (default **My parts**) and simulates with the python backend like the built-in plants.

Parts can be exported and imported as their `.json` spec.

Use **Windows** in the Lab toolbar to open **Schematic**, **3-D model**, or
**Analysis** in a separate browser window. You can move and resize each window
independently. The schematic window includes the parts library and inspector.
The analysis window includes instruments, console, metrics, and the analyzer.

The windows share the open project, live simulation, and time cursor. Use the
main Lab window to start or stop a run. The Lab session stays open when you
close a separate window. Closing the main window closes its separate windows.
If the browser blocks a window, allow pop-ups for the Lab address.

## Pins workspace

!!! info "The tool itself"
    What the tool can do on its own, how to build it and where its own documentation is: [Pin configurator](../tools/pin-configurator.md).

The pin configurator (the `externals/pin_configurator` submodule, a Flask application of its own) assigns pins with
conflict checks and generates the devicetree overlay, `prj.conf`, clock trees, peripheral and Kconfig settings and
Zephyr / Arduino / PlatformIO projects. The Lab runs it as a child process (`gui/pins.py`): **Start** picks a free
localhost port, runs its `run.py`, waits until `/api/boards` answers and shows it in the workspace's frame
(**⧉ Window** opens it in a browser window of its own). It stops with **Stop** or with the Lab. Its page calls
absolute `/api/...` paths, so it is framed rather than proxied.

Below them, **Firmware project: emulation setup** runs the setup builder (`emusetup.py`, also
`python -m embeddyn.mechatronics.devboards setup`) for a firmware folder: Renode debug scripts, VS Code tasks and the
cortex-debug launch, and `lab.yaml`, which **Open lab.yaml** opens here
([tutorial 13](../tutorials/mspm0c1104-pinout-debug.md)).

The configurator's own path fields have **Browse** buttons too: the folder of **Save to folder** for bare-metal output
and the *openFPGALoader executable override* of FPGA Bring-up. They open the operating system's dialog on the computer
the configurator runs on (`POST /api/path-dialog`).

The side panel lists the configurator's board packages that fit the dev boards of the open project, best first: the
package letter of an STM32 part number picks the pin count (STM32L476**R**G: `stm32l476_lqfp64`); click one to copy
its name for the configurator's board list. It also shows where the configurator was found, the Python that runs it,
missing modules and the process output.

| Setting | Default |
|---|---|
| `PIN_CONFIGURATOR_HOME` | `externals/pin_configurator` of this checkout (`git submodule update --init externals/pin_configurator`) |
| `PIN_CONFIGURATOR_PYTHON` | the Lab's own Python, which then needs the `pins` extra: `pip install -e '.[pins]'` (Flask, Werkzeug, pdfplumber, requests, PyYAML; part of the studio, full and dev bootstrap profiles) |

API: `GET /api/pins[?refresh=1]` (status; `refresh` checks the modules again), `POST /api/pins/start`,
`POST /api/pins/stop`, `POST /api/pins/match {"parts": [...]}`.

## HDL workspace

!!! info "The tool itself"
    What the tool can do on its own, how to build it and where its own documentation is: [OpenHDL Designer](../tools/openhdl-designer.md) and [openFPGALoader](../tools/openfpgaloader.md).

OpenHDL Designer (the `externals/openhdl-designer` submodule, a Node application of its own) is an FPGA design
workbench: a library of components with bus interfaces, memory maps and registers, hierarchical designs wired bus to
bus, IP-XACT import and export, HDL and register bank generation, a pin planner that reads and writes the vendors'
constraint files, simulation with a wave window, and a build flow (Yosys, nextpnr) with flow summary and netlist
viewer. Its **Debug** view runs a design on an emulator (the built bitstream decoded to a model) or on the
physical FPGA (openFPGALoader, with a generated probe to read and force pins); one switch changes the target. The
ECP5 image reader comes from `externals/renode/tools/fpga_emulator` when that is checked out. The Lab runs its built server as a child process (`gui/hdl.py`): **Start** picks a free localhost port and
shows the designer in the workspace; it stops with the Lab. **Open in** chooses the view it starts in, **Project**
opens one of the designer's saved projects, **Setup** shows the setup panel again.

**⇢ Use in the Lab** makes the chosen project the FPGA of the FPGA dev boards (F28069M + Spartan-6) dropped from
then on: the Lab fetches the project and its generated HDL from the designer and writes them, with a model
description, into `emulation/` next to the project (`POST /api/hdl/emulation`, `POST /api/hdl/projects`). The
model is compiled with Verilator at the first run. [An FPGA beside an MCU on SPI](../guides/fpga-mcu-spi.md)
walks through it.

**Write generated files** (the designer's File menu or HDL workspace) writes the HDL into the project's own folder
under `OPENHDL_DATA`: `<project>/<Output directory>`, where *Output directory* is a setting of the designer's Project
workspace (`generated` when empty) that cannot leave the project folder.

It has to be built once, in its folder: `corepack pnpm install && corepack pnpm build` (Node 20 or newer). The side
panel says what is missing.

| Variable | Default |
| --- | --- |
| `OPENHDL_DESIGNER_HOME` | `externals/openhdl-designer` of this checkout |
| `OPENHDL_NODE` | `node` from the path |
| `OPENHDL_DATA` | `~/.local/share/embeddyn/openhdl` (its projects and work folders) |
| `OSS_CAD_SUITE_ROOT` | none: simulation and the build flow then use the tools on the path |

API: `GET /api/hdl[?refresh=1]` (status; `refresh` looks for Node and the build again), `POST /api/hdl/start`,
`POST /api/hdl/stop`.

## Harness workspace

!!! info "The tool itself"
    What the tool can do on its own, how to build it and where its own documentation is: [RouteCore](../tools/routecore.md).

RouteCore Offline Studio (the `externals/route_core` submodule, a Node application of its own) is a wiring-harness
editor: connectors and devices with pin banks, wires and cables with routing patterns and colours, bundles, a 3-D
spatial view, BOM, formboard, revisions and exports, with a project in one SQLite `.routecore` file. The Lab runs
its server as a child process (`gui/harness.py`): **Start** picks a free localhost port and shows the studio in the
workspace; it stops with the Lab. RouteCore lets only the Lab's own page show it in a frame. Its **New** and
**Open** project dialogs have a **Browse…** panel that lists the folders of this computer (RouteCore's own
`GET /api/fs`, which answers only its own page).

![RouteCore's Open dialog with its folder list](../images/tools/routecore-open-browse.png)

![The Harness workspace with a project made from a Lab schematic](../images/lab-harness.png)

**⇢ Harness from the schematic** turns the open Lab project into a RouteCore project and opens it:

| Lab schematic | RouteCore |
|---|---|
| a part with pins (simulator, source, instrument, terminal) | a component at the same place |
| an input port | a pin on the west side, class signal input |
| an output port | a pin on the east side, class signal output |
| a wire | a wire between the two pins, labelled with the signal, one colour per signal |
| buses and 3-D bodies | left out: a bus is a medium of the simulation, its cable is drawn in RouteCore |

The project is `<project name>.routecore` in RouteCore's `projects` folder, next to the netlist it was made from
(`<project name>.netlist.json`). An existing project is kept unless you confirm: the harness work done in it
(routes, lengths, parts) would be lost. From there the work is RouteCore's: choose connectors and cables, route,
bundle, and export.

RouteCore needs Node 22.5 or newer (it uses Node's built-in SQLite) and no packages. Its compiled files are in
the repository; to rebuild them, in its folder:
`git submodule update --init references/editor-core && npm install && npm run build`.

| Variable | Default |
| --- | --- |
| `ROUTECORE_STUDIO_HOME` | `externals/route_core` of this checkout |
| `ROUTECORE_NODE` | `node` from the path |
| `ROUTECORE_HOME` | `~/.local/share/embeddyn/routecore` (its settings, part libraries and projects) |

API: `GET /api/harness[?refresh=1]` (status), `POST /api/harness/start`, `POST /api/harness/stop`,
`POST /api/harness/export` with `{graph, replace}` (answers `{exists: true}` when the project is there and
`replace` is not set). Without the GUI:
`node externals/route_core/scripts/import-netlist.mjs netlist.json --output harness.routecore`; the netlist format
is in RouteCore's README, and `embeddyn.mechatronics.gui.harness.netlist(graph)` writes it for a Lab graph.

## Debug probe and FPGA loader workspaces

!!! info "The tools themselves"
    [OpenOCD](../tools/openocd.md) and [openFPGALoader](../tools/openfpgaloader.md) each carry a browser GUI in
    their `gui/` folder. This section is about how the Lab runs them.

Both GUIs are a React page with a small Node server that starts the tool, streams its output and reads its lists.
The Lab starts that server as a child process (`gui/programmers.py`) on a free localhost port and shows the page in
a frame; only the Lab's own page may frame it, and the process stops with the Lab.

![OpenOCD Studio in the Debug probe workspace, opened from a catalog target](../images/lab-probe.png)

![The openFPGALoader Control Center in the FPGA loader workspace](../images/lab-loader.png)

**Paths inside the two GUIs.** Every path field of OpenOCD Studio (the OpenOCD executable and working folder in
Session Setup, the image and dump files, SVD, NAND, bitstream, SVF and XSVF files, MPLAB X / CCS project folders) has
a **Browse…** button. Its panel lists the folders of the computer the studio's bridge runs on, through the bridge's
`listDir` message, so the path is one OpenOCD can open. The Control Center's Browse buttons open the operating
system's file dialog on that computer (`zenity`, else `kdialog` on Linux); in **Read flash to file** mode the output
file is asked for with a Save dialog.

![Browse beside the image field of OpenOCD Studio's Flash page](../images/tools/openocd-studio-browse.png)

**Programming targets in the catalog.** `tools/programmer_catalog.py` reads the two submodules' own tables
(openFPGALoader's FPGA and SPI-flash lists; OpenOCD's SPI and NAND flash tables and its `tcl/target`, `tcl/fpga`
and `tcl/cpld` scripts) and writes `embeddyn/local/assets/programmer-targets.json`: 320 FPGAs, 279 memory chips and
601 microcontroller targets, tier `programming_target`, with IDCODEs or JEDEC ids, sizes and the OpenOCD script.
After updating a submodule, run it again; `--check` (and the test suite) fails when the file is out of date. In the
**Catalog** workspace, filter by kind `fpga`, `memory` or `mcu`. A target that OpenOCD has a script for gets
**Open in OpenOCD Studio**, which starts the studio on Session Setup with that target chosen; an FPGA gets
**Open in FPGA loader**, which fills in the part (the family name: add the package for a flash write, since the
bridge image depends on it).

Each GUI needs its build, which is not in the submodule: in its `gui/` folder, `npm ci && npm run build` (Node 20
or newer). A build made elsewhere works too.

| Variable | Default |
|---|---|
| `OPENOCD_GUI_HOME` | `externals/openocd/gui` (needs `dist/index.html` and `dist-electron/server.mjs`) |
| `OPENOCD_SCRIPTS` | `externals/openocd/tcl`: the scripts the studio lists and passes with `-s` |
| `OPENOCD_BIN` | `openocd` from the path (shown in the toolbar; the studio's own executable field decides what is started) |
| `OPENFPGALOADER_GUI_HOME` | `externals/openFPGALoader/gui` (needs `dist/public/index.html` and `dist/electron-backend/server.mjs`) |
| `OPENFPGALOADER_EXECUTABLE` | a build in the submodule, then `$OSS_CAD_SUITE_ROOT/bin`, then the path |
| `EMBEDDYN_NODE` | `node` from the path |

Uploaded images and the Control Center's settings go to `~/.local/share/embeddyn/openfpgaloader`.

API: `GET /api/probe[?refresh=1]` and `GET /api/loader[?refresh=1]` (status: build, Node, the tool and its
version), `POST /api/probe/start` and `POST /api/loader/start` with an optional `{choice: {...}}` that comes back
as `link` (the page with that chosen: `target`, `interface`, `board`, `page` for the studio; `part`, `board`,
`cable`, `mode`, `tab` for the Control Center), `POST /api/probe/stop`, `POST /api/loader/stop`.

## Mechanical workspace

!!! info "The tool itself"
    What the tool can do on its own, how to build it and where its own documentation is: [SolidCraft](../tools/solidcraft.md) and [SolidCraft Multiphysics](../tools/solidcraft-multiphysics.md).

SolidCraft (the `externals/solidcraft` submodule, a Rust application of its own) is a parametric 3-D CAD program:
sketches and features on a timeline, assemblies with joints and motion studies, sheet metal, STEP and mesh exchange.
This fork adds a **Multiphysics** workspace whose studies are saved in the design file. It is a native program with
its own window, so the Lab does not show it in a frame; the workspace is the Lab's side of it. The guide
[Mechanical design and physical simulation](../guides/mechanical-multiphysics.md) walks through it.

![The Mechanical workspace with a design, its mass and its exports](../images/lab-mechanical.png)

| Control | What it does |
|---|---|
| **Designs** | the `.sc` designs and STEP files of the designs folder; picking one shows its preview, bodies, volume, surface, mass, parameters and Multiphysics studies with their runs |
| **＋ New design**, **Add file…** | an empty design, or a copy of a design or STEP file from this computer |
| **▶ Open in SolidCraft** | starts the SolidCraft window on the design, with the companion flow solver named so that studies run; **■ Close window** stops it |
| **Export for the other engines** | STEP, GLB and STL (geometry and meshes), URDF, SDF and MJCF (links and joints for Webots, Gazebo and MuJoCo), and the analysis snapshot (a welded mesh per body with named faces, materials and parameters) into `exports/<design>/` |

Everything the workspace reads comes from the headless `solidcraft-cli`, so it works without the window. While the
window is open the Lab can also talk to it over SolidCraft's control channel (JSON lines on localhost, a token per
launch): `POST /api/mechanical/request` with `{method, params}`, for example `document.inspect` or
`engine.execute` with a command.

| Variable | Default |
|---|---|
| `SOLIDCRAFT_HOME` | `externals/solidcraft` of this checkout, built there |
| `SOLIDCRAFT_APP`, `SOLIDCRAFT_CLI`, `SOLIDCRAFT_CFD_SOLVE` | the programs in that tree's `target/release` (the solver in `companion/cfd-solvers-rs/target/release`), else from the path |
| `EMBEDDYN_MECHANICAL_HOME` | `~/.local/share/embeddyn/mechanical` (the designs and their exports) |

Build it once in its folder with Rust 1.95 or newer: `cargo build --release -p solidcraft -p solidcraft-cli`, and
for the solver `cd companion/cfd-solvers-rs && cargo build --release --locked --target-dir target`. The submodule
is large (about 20,000 files); a checkout elsewhere works as well when `SOLIDCRAFT_HOME` names it.

The API: `GET /api/mechanical` (status and designs), `GET /api/mechanical/preview?name=`, and `POST
/api/mechanical/new`, `add`, `inspect`, `export`, `open`, `close` and `request`. From Python:
`embeddyn.mechatronics.gui.mechanical.Mechanical`.

## UI workspace

!!! info "The tool itself"
    What the tool can do on its own, how to build it and where its own documentation is: [Universal UI Designer](../tools/ui-designer.md).

Universal UI Designer (the `externals/astro_ui_designer` submodule, a Node application of its own) is a visual
editor for user interfaces that reads and writes real sources: web pages (Astro, React, Vue, Svelte, HTML), Qt
Quick, Python GUIs and LVGL screens for embedded displays, with prototypes and a simulation of the designed
screens. The Lab runs its server as a child process on a free localhost port and shows it in the **UI** workspace;
it stops with the Lab.

![The UI workspace with the designer's start page](../images/lab-ui.png)

The designer guards its page and its file API with a token made for each launch. The Lab makes that token and opens
the frame with it; the bare address stays locked for anything else on the computer, and only the Lab's own page may
frame the designer. **Open folder…** makes a folder of this computer the designer's workspace: the sources of an
operator panel, or the screens of a display firmware. It starts on `~/.local/share/embeddyn/ui`. Inside the
designer, **Sync → Open Workspace** has a **Browse…** button beside its path field: it opens the operating
system's folder dialog on this computer and only fills the field.

| Variable | Default |
|---|---|
| `ASTRO_UI_DESIGNER_HOME` | `externals/astro_ui_designer` of this checkout |
| `ASTRO_UI_DESIGNER_NODE` | `node` from the path (22 or newer) |
| `EMBEDDYN_UI_HOME` | `~/.local/share/embeddyn/ui` |

The API: `GET /api/uidesign`, `POST /api/uidesign/start`, `stop` and `open` with `{folder}`. A designer older than
the one that knows `ASTRO_UI_DESIGNER_EMBED_ORIGINS` refuses every frame; the workspace then offers **⧉ Window**.

## States workspace

!!! info "The tool itself"
    What the editor can do, its code generators and its use with cortex-debug: [CHSM](../tools/chsm.md).

State machines as a drawing and as a linear statechart (the `externals/chsm` submodule; `CHSM_HOME` names another
checkout). The editor runs in the Lab's own process: it needs no build and starts with the workspace. Drawings are kept
in `~/.local/share/embeddyn/states` (`EMBEDDYN_STATES_HOME`); the examples, the private libraries and the folder the Lab
was started in are in the file dialog too, and so are the open project's folder and the home folder: **Open** and
**Save As** reach drawings there and nowhere else on the computer (`POST /chsm/api/list` refuses other folders).

![The States workspace follows emulated firmware, with the heat map](../images/lab-states.png)

**Follow the run** shows where the firmware of the latest run is: the active states, each transition as a moving dot, and
a heat map of recent or average activity, in simulated time. A new run is followed by itself. Two sources on the **Live**
tab belong to the Lab:

| Source | What it needs |
|---|---|
| Run of this Lab: serial text | the program writes `@oven off TOAST toasting` for each event; C from CHSM does with `-DOVEN_TRACE` |
| Run of this Lab: state variable in memory | nothing in the program: the name of the variable. Read after every step of the co-simulation; no signals |

Switch on *A click on a transition sends its event to the system* and a click writes `@oven TOAST` to the UART; the
generated `oven_command()` takes it.

**Add to the schematic** makes the drawing a part that runs without firmware, beside it or in its place:

```yaml
model:
  domain: firmware
  model: statecharts/oven.html
  options:
    backend: python
    max_step: 1.0
    parameters: {tick: TICK, period: 0.01}        # the signal TICK every 10 ms
    inputs: {TOAST: user.toast, DOOR_OPEN: user.door}
    outputs: {heater: oven.heater, state: oven.state}
    events: {trace: oven.trace}
```

Inputs are its signals (sent when the input rises above 0.5), the guards without C in the drawing, and the variables that
its C does not write. Outputs are `state` (its number in the generated code), `in_<state>` for each state, and the
variables that its C writes.

The example `oven-states-l476.yaml` runs the same oven twice, as generated C on an emulated STM32L476 and as the drawing.
Build the firmware first: `make -C examples/mechatronics/statecharts/oven-l476`.

The API: `GET /chsm/` (the page), `GET /chsm/api/events` (server-sent events), `POST /chsm/api/<name>` (the methods of
`Service` in `externals/chsm/chsm/service.py`) and `POST /api/states/part` with `{path, id, root}`.

## Wokwi projects

**Open ▾ ▸ Wokwi project** imports a [Wokwi](https://wokwi.com) project and exports a Lab project back
(`gui/wokwi.py`, API `POST /api/wokwi/import` and `/api/wokwi/export`).

- **Import:** give the project's folder (or its `diagram.json`) on this computer, or upload `diagram.json` and
  `wokwi.toml` from the browser. The Lab traces the diagram's nets: a resistor passes a logic level through, a push
  button joins its sides when pressed. Then it builds:

  | Wokwi | Lab |
  |---|---|
  | `wokwi-arduino-uno`, `-nano`, `-mega` | the Arduino Uno R3, Nano, Mega 2560 dev boards (AVR core in Renode) |
  | `wokwi-pi-pico`, `board-pi-pico-w` | Raspberry Pi Pico (a Pico W runs without radio) |
  | `wokwi-esp32-devkit-v1`, `board-esp32-devkit-c-v4` | the classic ESP32 board (T-Beam; merged flash image) |
  | an LED between a board pin and GND (or from the supply: active low) | an LED instrument on a GPIO output binding |
  | a push button or slide switch between a board pin and GND (pull-up) or the supply | a switch on a GPIO input binding |

  The firmware named in `wokwi.toml` becomes the board's firmware: `elf` if it is there, else `firmware`. An
  Intel HEX for an AVR board is converted to an ELF in `.embeddyn/wokwi/`. Everything else, such as resistors,
  sensors and displays without a Lab model, is kept with the whole diagram in `metadata.wokwi`. The Console lists
  what was mapped, kept and doubtful. The project is new and unsaved: **Save** writes it as `.yaml` in the Wokwi
  folder.
- **Export:** **Export…** writes `diagram.json` and `wokwi.toml` into a folder; **Download** gives `diagram.json`.
  The export starts from the imported diagram, so kept parts and wires come back unchanged. It then moves parts to
  their Lab positions, leaves out parts deleted in the Lab, and adds boards, LEDs and switches built in the Lab
  that are wired to a board's GPIO bindings. A board's own LEDs and buttons belong to the Wokwi board and are not
  added twice. `wokwi.toml` keeps the imported settings (paths moved to the export folder) until the board gets
  another firmware.

## Building a system

**Dev boards** (first in the parts library) are whole development boards: dropping one adds the board running a
demo, plus an LED instrument per LED, a push button per user button and a serial monitor on its console, all
wired. Set your own firmware in the inspector's **Firmware** field. See [Dev boards in the Lab](../guides/dev-boards.md).

* **Add a part:** drag it from the library onto the schematic, or double-click it.
* **Create a component:** click **＋ Component…** in the parts library. Give the
  symbol a name and add its input and output pins with optional units. Select
  the symbol and use **Edit component…** in the inspector to change it later.
  Custom components and their dashed schematic wires are saved in the project
  as drawing metadata.
* **Wire:** drag from an output pin (right side) to an input pin (left side). One
  driver per input; a new wire replaces the old one. Depending on the input, a wire is
  one of three kinds:
  * **net** (green): a python or FMU input reads the signal directly (`options.inputs`).
  * **coupling** (blue): the input has its own signal, such as a Renode ADC binding. The
    wire becomes a `couplings:` entry. Select it to set gain, offset, clamp, dead band,
    quantisation or a delay in steps.
  * **probe** (orange, dashed): an instrument or 3-D body observes a signal. Probes never
    change the simulation. An instrument can also pick any signal from the inspector,
    even one no part exposes as a pin.
  * **bus** (thick brown): an event connection through a bus node (see below).

  A wire between pins of different units is drawn red and dashed. Check names the
  conversion when it knows one (rad → deg: gain 57.2958); put a coupling with that gain
  between them.
* **Edit a part:** the inspector shows python plant parameters, with defaults as
  placeholders, and every backend option as YAML. **Apply options** re-derives the pins;
  for example, set `bindings:` on a Renode MCU and its ADC, GPIO, PWM and memory
  bindings appear as pins.
* **Delete:** select a part or wire, then press Delete, or use the button in the inspector.
* **Buses:** boards that exchange frames (CAN, BLE, Wi-Fi, UART, I2C, SPI, RS-485,
  Ethernet…) have square **⇄ event pins**, labelled with their topic. Each topic is a
  **bus node** (`═`, brown): publishers' event outputs wire to its *from boards* pin, and
  its *to boards* pin wires to the subscribers' event inputs. Under the hood these wires
  are the boards' `events:` / `subscribe:` options; a Renode MCU's CAN bridge shows
  `can:tx` / `can:rx`.
  * **Connect:** wire an event pin to a bus, or straight to another board's event pin
    (they share the publisher's topic).
  * **Disconnect:** delete the wire, or delete the bus to take every board off it.
  * **Add:** drag **Bus / radio channel** from *Buses*. It starts as `bus1`, `bus2`… A bus
    with no boards yet is kept in `metadata.gui.buses`.
  * **Inspect and edit:** select a bus to see its publishers and subscribers. There you can:
    * rename its **topic**: the boards, its medium and the analyzer's topic follow;
    * pick its **protocol** when the topic name does not say it (stored as
      `media.<topic>.protocol`; cable checks and faults follow it);
    * set a bit error rate, a loss and **faults** (the same presets as the analyzer's
      Medium panel), or clean the medium;
    * click **Decode in the analyzer** to add its topic to `metadata.analyzer.topics`.
  * **Watch:** during a run every bus node counts its traffic: frames, frames per second
    (over the last 0.1 s of simulated time), frames the medium lost, error frames and
    impaired frames (⚡). The count turns red when frames are lost
    (`GET /api/buses?session=…`).
  Boards from the library join their usual topic as they are dropped: an I2C master and
  a TMP102 land on the `i2c` bus together, CANopen nodes on `can.tx` / `can` with the
  CAN bus model.
* **Check** also reviews the wiring:
  * outputs that write the same signal (an error);
  * inputs that read a signal nothing writes (they stay at its initial value);
  * unit mismatches, with the conversion;
  * buses with publishers but no subscribers, or the other way round;
  * event pins on no bus.
* **Pan / zoom / fit:** drag the background, use the mouse wheel, press **F** or click **Fit**.

| Library category | Parts |
|---|---|
| Controllers | STM32L476 servo firmware (Renode), Renode MCU (generic), PI controller, servo pulse generator |
| Electrical | DC motor armature, SPICE circuit (ngspice-shared) |
| Mechanical | RC servo, geared drivetrain, MuJoCo model (pins from the MJCF), Webots world, FMU |
| Thermal | winding thermal RC |
| Buses | bus / radio channel, CAN bus (arbitration), CAN restbus |
| Wired boards | CANopen master, axis and sensor nodes; I2C master + TMP102; SPI master + LIS3DH; GPS → NMEA reader (UART); Modbus RTU master and slave (RS-485); Ethernet PLC and remote I/O (Modbus/TCP) |
| Radio boards | CANopen → BLE gateway, BLE → Wi-Fi bridge, open and WPA2 access points, WPA2 station, deauther, BLE beacon / sensor / phone, NFC reader and NTAG213, EM4100 card, UHF Gen2 reader and tags, LoRaWAN node and gateway |
| Sources | function generator (sine, square, triangle, sawtooth, step, ramp, pulse, DC), CSV replay, slider, switch |
| Instruments | oscilloscope, multimeter, logic analyser, X-Y plotter, gauge, LED, watch table, serial monitor (Renode UART console with a send box) |
| 3-D bodies | servo + arm, motor shaft, pendulum, wheeled cart, linear slide, lamp, bar, Arduino part (any part of the [Arduino bench](#arduino-bench), to scale) |

The function generator runs inside the simulation as a python plant
(`embeddyn.mechatronics.gui.sources:FunctionGenerator`), so it is exact at every step
and a saved project behaves the same from the CLI.

## Running and measuring

* **▶ Run** (F5) checks the project and starts it in a background thread on the server.
  Rows stream to the browser while it runs. Instruments, pin values and the 3-D view update
  live. **❚❚** pauses, **■** stops. Simulators are shut down cleanly, Renode included.
* **real-time ×** paces the run to the wall clock times the factor; untick it to run as fast
  as possible. Renode-in-the-loop usually runs slower than real time.
* **Live controls:** a slider or switch from *Sources* drives its signal. Moving it during a
  run applies at the next macro step (`CoSimulationOrchestrator.forced`). Its value is saved
  as the signal's initial value.
* **Instruments:**
  * oscilloscope: four channels, roll or sweep, 1 ms…60 s or the whole run, stacked or
    overlaid, auto-scaled with min/max decimation;
  * multimeter: value, mean, RMS, min, max or peak-to-peak over a window;
  * logic analyser: eight channels with a threshold, plus frequency and duty of each channel;
  * also an X-Y plotter, gauge, LED and watch table.
* **After a run:** drag the time cursor, or press **⟲ replay**, to scrub or replay the
  recording. Every instrument and the 3-D view follow the cursor. **CSV** downloads the run.
  **Metrics** shows the project's `metrics:` results.
* **Analyzer** (dock tab): decoded CAN/CANopen, BLE and 802.11 traffic of the run, with
  protocol toggles, a filter, one lane per sender, a field tree with a linked hex dump, and
  pcap export. Clicking a packet moves the time cursor there. Its **Changes** view shows
  one row per message with the changed bytes highlighted, bit flip counts, and any byte
  range read as an integer and plotted, for reverse engineering. It can also find the bytes
  that follow a signal, name them into the decoder, export a DBC, open real captures
  (pcap, pcapng, candump) and send or replay frames into the run. It decodes CAN/CANopen,
  BLE, Wi-Fi, NFC, RFID (EM4100, EPC Gen2) and LoRaWAN, and its **⚡ Medium** panel adds
  noise, loss, fading, interference and crosstalk to any bus or radio, live. See
  [Multi-board buses, radios and the analyzer](multiboard-comms.md#in-the-lab).
* **3-D view:** drag to orbit, shift- or right-drag to pan, wheel to zoom, double-click to
  re-frame. Angles follow the signal unit (deg or rad) unless the body's `unit` is set.
* **Exact 3-D board:** a board read from its Gerber files (Scan → Board files → **Import & open**) gets a
  **board in 3-D** card (instrument `board_3d`, model `board3d.json` beside the project, served by
  `GET /api/board3d-file?project=...`); a board made from a `.kicad_pcb` in the board editor shows the exact board in
  its board card's **3-D** view (`GET /api/board-3d?board=id` answers `exact: true`). The board is cut from its
  outline with its holes, its faces are painted from copper, mask and silk, and its parts are KiCad's 3-D models
  (from the folder in `EMBEDDYN_KICAD_3D`) or bodies made from their package. LEDs glow through their lens, buttons
  go down and displays show their frames on the top of the display. See
  [the exact 3-D board](../guides/pcb-files.md#the-exact-3-d-board): what makes it exact, where the KiCad models come
  from and their licence, limits.

## Arduino bench

`embeddyn/mechatronics/arduino_parts.py` is one table of what sits on a maker's desk: 57 boards and shields (the
Arduino UNO, Mega, Nano, MKR, GIGA and Portenta lines, ESP32 and ESP8266 kits, Pico, Teensy, Blue Pill, XIAO,
Feather, micro:bit, breadboards, motor, Ethernet, CNC and display shields), 134 sensor modules, 116 displays and LEDs (35 of them Waveshare e-paper, OLED and LCD modules)
and 90 actuators and drivers. Most of the parts added since the first version came from the
[popular-parts batches](parts-added.md). Every part has its pins, its size, a 3-D shape built from boxes and cylinders in
millimetres, and what runs it:

| Tier | Meaning | Count |
|---|---|---|
| `lab_devboard` | the board is one of the Lab's [dev boards](../guides/dev-boards.md): it boots firmware in Renode | 8 |
| `driver_compatible` | the embeddyn Renode build has a model of the part (`Peripherals/Parts`, the class is in the row) or a board file for it, written against the real Arduino library | 320 |
| `shape_only` | geometry, pins and a Webots device; no electrical model yet | 69 |

The rows also name the Arduino library and core (`fqbn`), the Wokwi part type and the Webots device where there is
one. `python -m embeddyn.mechatronics.arduino_parts write` regenerates the catalog file
(`embeddyn/local/assets/arduino-parts.json`); the tests fail when it is out of date.

![An Arduino UNO in the catalog with its 3-D preview](../images/lab-arduino-catalog.png)

**In the catalog.** Filter by kind `devboard`, `sensor`, `display` or `actuator`, or by tier. A part with a shape
shows it in the detail panel (drag to turn, wheel to zoom) with three buttons: **Add to the 3-D view** (a body in the
open project), **Webots PROTO** (downloads the part's PROTO) and, for a Lab dev board, **Add the dev board**.

**In the 3-D view.** The body **Arduino part** (library, *3-D bodies*) draws any part to scale: set `component` to
the catalog id (`servo-sg90`, `hc-sr04`, `arduino-uno-r3`). A signal wired to `value` turns the moving piece of a
servo, motor, stepper or potentiometer (degrees or radians), slides a solenoid or linear actuator (metres), or
dims the LEDs of a part that glows (0 to 1).

![Arduino parts as bodies of the 3-D view](../images/lab-arduino-scene.png)

**Displays.** Every dot-matrix display of the bench (58: character LCDs, OLEDs, TFTs, e-paper, the Nokia 5110,
ST7920, MAX7219 matrices, the GIGA Display Shield) carries its glass in the catalog row (`panel`): the dot matrix
(`pixels`), the area it covers (`active_mm`, so `pitch_mm`), how the glass sits on the module (`mount`, a portrait
TFT on a landscape board is a quarter turn), the controller and its display RAM (`ram`, `ram_offset`: the SH1106's
132 columns, the ST7735 green tab's 2/1 offset, the HD44780's 40 x 2 DDRAM) and how a dot looks (`dot`, `fill`,
`on`, `off`). The screen of the 3-D shape is exactly the active area, and dot (0, 0) is where the controller shows
its first RAM cell with its reset scan direction. Wire a display signal (a `displays` binding of a Renode
instance, the same one the LCD card plays) to the part's `frame` input and the 3-D view puts each frame on the
glass, one block of texels per dot with the gap between dots, so a turned or mirrored picture looks turned or
mirrored as on the real module. Until a frame comes, the glass shows a test pattern with a marked dot (0, 0).
NeoPixel parts take the colours of their LEDs, in chain order, from the same kind of frame. Webots PROTOs of the
displays are `Display` devices of the glass's resolution whose picture lands on a quad of the active area.

Each panel also names the Renode model and the settings that make the controller this module (`renode`: class and
`settings` for the platform description), plus `zones` for glass lit in two colours (the yellow/blue 0.96 in OLED,
top 16 rows yellow), `round` for the GC9A01 (no dots in the corners), and `color: epaper`, whose frames are the
colours of the glass itself (paper white, ink black, red).

| Glass | Model | What the model does like the chip |
|---|---|---|
| SSD1306 128 x 64 / 128 x 32, SSD1309 | `Parts.SSD1306` (`height: 32` for the 0.91 in) | the glass is bonded to 64 or 32 COM lines in alternative or sequential order: a 128 x 32 glass needs `0xDA 0x02` and multiplex `0xA8 0x1F`, a wrong value shows the interleaved rows the real module shows; display offset, start line, segment and COM remap |
| SH1106 1.3 in | `Parts.SH1106` | 132-column RAM, glass from column 2, page addressing only (0x20 is no command) |
| SSD1327 1.5 in grey | `Parts.SSD1327` | 16 grey levels, nibble order and COM split from remap (glass wired for 0x51), I2C and SPI |
| SSD1351 1.5 in RGB | `Parts.SSD1351` | 65k / 262k colour, command lock, C-B-A order (glass wired for 0x74), display offset 0x60 at reset |
| ST7735S, ST7789, GC9A01, ILI9488, ILI9341 | `Video.MipiTftPanel` (`Video.ILI9341` is its preset) | RAM larger than the glass with the module's offsets (0.96 in: 26/1, 1.14 in: 52/40, 1.47 in: 34/0, 1.69 in: 0/20, 1.9 in: 35/0, 1.44 in: 2/3), MADCTL turns and mirrors, BGR, 16/18 bit, IPS glass needs inversion on (0x21) for the right colours, vertical scrolling, partial and idle modes, ID reads; off or asleep the glass is black (IPS) or white (TN) |
| SSD1680 / SSD1681 / SSD1683 e-paper | `Parts.SSD168x` | black-white and red RAM (0x24, 0x26), window and counters, auto fill, RAM options (0x21: bypass, inverse, source S8 start), the picture changes only on a display update (0x22, 0x20) after the full or partial refresh time, with BUSY high meanwhile; deep sleep ignores commands; after the host loads a 4-grey waveform (0x32) a black-and-white panel shows four grey levels from the two RAMs |
| UC8179 / UC8151 e-paper | `Parts.UC81xx` | DTM1/DTM2, resolution and partial window, panel setting (scan direction), VCOM/data interval (which bit value is black), refresh only after power on (0x04), BUSY_N low while busy |
| LCD1602 I2C / RGB (AiP31068L) | `Parts.AIP31068` | HD44780 instruction set over I2C with the Co/RS control byte, same A00 font and CGRAM; with `backlight:` a `Parts.PCA9633` (the RGB module's LED driver at 0x60: MODE1 sleep, LEDOUT, PWM, group dimming or blinking) and the frame is dark characters on the backlight colour |
| SSD1351 1.27 in 128 x 96 | `Parts.SSD1351` (`height: 96`) | 96 of the 128 COM lines: with the drivers' set-up (remap 0x74, multiplex 127, offset 0) RAM rows 0 to 95 are on the glass |
| PCD8544 (Nokia 5110) | `Parts.PCD8544` | 6 banks x 84 bytes, horizontal or vertical addressing, power down, blank / all on / normal / inverse, extended set (Vop, bias, temperature) |
| ST7920 (12864) | `Parts.ST7920` | serial mode (sync byte, nibbles), basic and extended sets, 256 x 32 graphic RAM folded into the 128 x 64 glass, DDRAM text ORed in |

`tests/mechatronics/test_display_models.py` sends each model the bytes a driver sends (and some wrong ones) in
Renode and reads the glass back through `Video.DisplayFrame` (opt-in: needs `RENODE_BIN`).

Controller level, in the Renode models that serve frames (`Video.DisplayFrame`): the ILI9341 keeps its memory in
glass coordinates and maps the address counter through memory access control (0x36: MV, MX, MY; upright with MX,
the value 0x48 the Arduino libraries send), BGR order, 16 or 18 bits per pixel (0x3A), inversion and sleep; the
HD44780 (parallel and PCF8574) shows its glass dot for dot through the A00 character ROM and the eight CGRAM
characters, with display shift and the cursor line; a MAX7219 chain is one row of 8 x 8 matrices, device 0 on the
right as on FC-16 boards, the dots as bright as the intensity register says. The SSD1306, SSD1329 and the STM32
LTDC served frames before. Every dot-matrix display of the bench except the 8 x 8 matrix without a controller now has a
model that serves its frames. Still approximations: the ST7920's text mode draws the A00 5 x 7 glyphs, not the
chip's own 8 x 16 font, and the e-paper models change the picture in one step after the refresh time instead of
showing the flashing of a real waveform.

`examples/mechatronics/giga-display-lab.yaml` shows it with real firmware: the Arduino GIGA R1 draws with
Arduino_GigaDisplay_GFX, and the shield in the 3-D view shows what the LTDC scans out.

![The GIGA Display Shield in the 3-D view, showing the firmware's frame](../images/lab-display-glass.png)

**On the breadboard.** The **3-D** button of the Breadboard tab shows the board as a model that runs: build it with the
mouse, watch voltages and currents, use a meter and a scope ([guide](../guides/breadboard.md)). **＋ Arduino part…**
sets catalog parts next to the board (a Nano, a servo, a display); they are kept in the layout file as `props`. They
are scenery: the circuit is still the netlist.

![The breadboard in 3-D with Arduino parts beside it](../images/lab-breadboard-3d.png)

**In Webots.** `python -m embeddyn.mechatronics.arduino_parts world bench.wbt [id ...]` writes a world and one
PROTO per part (`proto DIR [id ...]` writes only the PROTOs; the Lab does the same with
`POST /api/arduino/webots`). A part becomes the Webots node that matches it: range finders a `DistanceSensor`
(sonar, laser or infra-red, with their range), servos, motors and steppers a `HingeJoint` with a `RotationalMotor`
and a `PositionSensor` (torque, speed and travel from the datasheet), solenoids and linear actuators a
`SliderJoint` with a `LinearMotor`, LEDs an `LED`, displays a `Display`, cameras a `Camera`, IMUs, compasses, GPS,
light, touch and force sensors their own nodes, buzzers a `Speaker`; the rest a `Solid`. Devices must sit below a
`Robot` (Webots refuses them elsewhere): the generated world puts all parts under one robot named `bench`, and a
controller reaches each device by the part's id. All 267 load in Webots R2025a without a warning, except that a
force sensor asks for `physics` before it measures.

API: `GET /api/arduino/parts` (every part by id: shape, size, pins, backends), `GET /api/arduino/proto?id=…`,
`POST /api/arduino/webots` with `{ids?, folder? | root?}`.

What is not there: the shapes are simplified blocks, not CAD models; sizes of generic modules are typical ones;
the breadboard's Arduino parts are not wired into the circuit; and a `shape_only` part has no behaviour in a run.

## Breadboard view

The **Breadboard** tab draws every ngspice circuit of the project the way it would sit on a
solderless breadboard, in the manner of Fritzing:

* resistors carry colour bands, from their value or from the `.param` / `{{signal}}` they
  refer to;
* ceramic and electrolytic capacitors, inductors, diodes and LEDs (IR LEDs glow violet) are
  drawn as such;
* transistors are TO-92 packages, power MOSFETs TO-220, with their legs in the real
  part's order, so a part plugged in as drawn is wired as simulated:
  * E-B-C for 2N3904, 2N3906 and 2N2222A, but C-B-E for BC547 and BC557;
  * S-G-D for the 2N7000, D-G-S for BS170 and BS250;
  * G-D-S for TO-220 MOSFETs;
  * D-S-G for JFETs.

  Leg order is left to right with the flat or labelled face toward you; the part's
  tooltip repeats it.
* LEDs show their flat (cathode) rim and a + on the anode side;
* switches, dependent sources and subcircuits are DIP chips across the trench;
* behavioural `B` sources are small `ƒ` chips;
* zero-volt sense sources are yellow ammeters.

Sources sit beside the board as modules: a bench supply, a function generator (`PULSE`,
`SIN` and the like), an **MCU pin** for an `external` source fed by a firmware-domain
instance, or a signal input for any other instance. Jumper wires run from the modules to
the board: red for the supply rail, black for ground, other colours by net.

```text
┌ toolbar: circuit ▾ · ＋ Part ▾ · ↶ · Auto-layout · Netlist… · Save layout · Export .cir · ✓ matches netlist ┐
│ [Bench supply 5 V]──red──┐   ┌──────────── breadboard (rails, a–e │ trench │ f–j) ─────────────────┐  │
│ [MCU pin · gpio ]──────┐ └──▶│  Rled ▭▭▭  D1 ◉ IR   Q2 ◗ PT   Q1 ◗ NPN   Bcmp ƒ   Rout ▭▭▭  Cout ◍  │  │
│ [Current input  ]────┐ └────▶│  Vsled [A 23.7 mA]        ⚑ V(rx) = 126 mV    ⚑ V(rx_out) = 3.3 V │  │
└──────────────────────┴───────┴────────────────────────────────────────────────────────────────────┴──┘
```

**Connectivity follows the real board.** The five holes of a column half (a–e or f–j) form
one strip, each power rail is one conductor, and a jumper joins its two ends. Hover a hole,
leg or wire to see its net, with every hole on that net lit up. The status line and the
inspector compare the board with the netlist:

* **open**: a netlist net is split into unconnected pieces;
* **short**: one piece joins different nets;
* **unplaced**: a leg is in no hole.

**Editing:**

* drag a part to move all its legs, or drag a leg end to bend it to another hole;
* drag from a free hole or a module terminal to draw a jumper;
* select a part to edit its value or model and see its pins, nets and SPICE card;
* **Del** removes a part or wire, **R** swaps a part's legs, **Ctrl+Z** undoes, **F** fits.
* **＋ Part** adds resistors, capacitors, LEDs (red, 940 nm IR), photodiodes, 1N4148,
  2N3904/2N3906, a phototransistor, MOSFETs, a bench supply, a function generator and an
  ammeter. Each added part brings its `.model` card.

**Live values:** after or during a run, the bound vectors show on the board:

* `V(node)` as a flag on the net;
* `i(Vsense)` on its ammeter;
* input sources on their module's display;
* an LED lights with the current of the ammeter in series with it.

Flags name the instances that read the signal (`→ beam`). They follow the time cursor and
replay like the instruments.

**Files:**

* **Save layout** (and the project's Save) writes `<netlist>.breadboard.yaml` next to the
  netlist. Without one, the board is laid out automatically in signal-flow order, starting
  from the nets the modules drive.
* **Netlist…** shows the netlist the board makes.
* **Export .cir** writes it out. Element cards get the board's nets and values. Removed
  parts stay as comments, and added parts and their model cards go before `.end`. Every
  other line (`.param`, `.model`, comments, `{{placeholders}}`) is kept.

**Overview:** the modules show where each circuit input comes from (for example
`strobe firmware → electrical.gpio` on an MCU pin). The probe flags show which instances
read each output, so one board shows the whole electrical side of the co-simulation.

## Scan view

The **Scan** tab reads a printed schematic into a netlist: a PDF (exported from an EDA
tool, or scanned) or pictures (PNG, JPEG, TIFF ...). Drop the files on the tab, choose
them, or type their paths (several files are the pages of one design). The scan runs the
[schematic scanner](../guides/schematic-scan.md) on the Lab server and writes
`schematic.net`, `scan.json` and an overlay per page into `.embeddyn/scans/NAME` in the
project folder (or the **out** folder).

* The page shows the overlay: each net in its own colour, parts boxed with their
  reference, pins as dots (red: number guessed). Wheel zooms, drag pans, double-click fits.
* **Parts** and **Nets** list what was read. Clicking a part zooms to it and marks its pins;
  clicking a net marks every pin on it, on its page.
* **reference** scores the scan against a known KiCad netlist (precision and recall of pin
  connections, identical nets, matching values).
* **Import as an emulated board** runs the board importer on the scanned netlist: Renode
  board, bindings and a project in `<scan folder>/board`, then opens the project.
  **substitute** (`REF=PART`) emulates a part as another library part, or names the MCU
  when its value was not read. **firmware** sets an ELF/HEX/BIN for the board to run.

A vector PDF scans in seconds. A picture takes a minute or more because of OCR, and dense
black-and-white pictures are not reliable yet: check the overlay before importing.

**Board photos** (the mode menu at the left of the tab's toolbar) reads a real board instead of
a drawing: give the **top** photo, optionally the **bottom** photo, **close-ups** for the
markings and the board **size** in mm (chosen files fill the fields in that order). Reading
takes one to a few minutes. The pages are the straightened top and bottom with each net's
copper in colour, and a draft net-label **schematic**. Clicking a part shows its package (and
the alternatives), body size, marking and how it decodes; typing the marking and **Apply**
decodes it, numbers its pins from the marking's direction and rewrites the netlist. The
**SMD decoder** box decodes any marking (`472`, `A7` + `SOT-23`, `74HC595D`) or finds the
package for a body size. See [Reverse engineer a board from photos](../guides/pcb-photo.md).

**Board files (Gerber / PDF)** reads a board from its manufacturing files: the **Gerbers** (a folder,
a `.zip` or the files), optionally the **drill** file, the **placement** (pick-and-place / CPL) file,
an **IPC-356** netlist and an **assembly PDF** with its BOM; files chosen or dropped on the tab are
sorted into these fields by name. Nets are exact when the Gerbers carry X2 attributes or an IPC-356
netlist is given, else traced from the copper. The pages are the top and bottom copper coloured by
net, the draft schematic and the PDF's pages; clicking a part shows its package, side, part number
and source. See [Read a board from its manufacturing files](../guides/pcb-files.md).

![Board files read in the Scan view: copper coloured by net, parts with their package](../images/pcb-files/scan-files.png)

## Files

Saving writes an ordinary project file. Simulator instances, signals and couplings
go where the CLI expects them. Sections the Lab does not edit (`metrics`,
`verification`, `scheduler`, `parameters`, `components`) are kept verbatim. The
layout, sources, instruments and 3-D bodies are stored under `metadata.gui`, which
the CLI ignores. **Save as** into another folder rewrites relative model, script,
firmware, bindings and log paths so they still resolve.

Projects without `metadata.gui` open with an automatic layout in columns:
sources | firmware | electrical | mechanical | observers. A coupling whose signal no
part exposes gets a net-label terminal.

## Choosing files and folders

![Browse beside the placement field, then a scan of the board files](../images/lab/lab-browse-scan.gif)

Every field that takes a file or folder has a **Browse…** button next to it. It opens the Lab's own
picker, which lists folders on the computer the Lab runs on. The browser's file dialog can't be
used for this: it only hands over a copy of the file, never its path. In the picker:

* **↑**, **⌂** and **Project** go to the parent folder, the home folder and the project folder. The
  drop-down lists the roots, or the drive letters on Windows.
* You can type a folder into the path box and press Enter.
* A field that expects certain file types shows only those; untick the box to see every file. Tick
  **hidden** to see dot-files.
* Fields that are relative to the project folder (or to a firmware project) get a relative path back.
* Save As, opening a netlist or a capture, the Wokwi export folder, adding a Mechanical design and
  the UI designer's folder all use the same picker.
* The tools in the other workspaces have Browse buttons of their own: OpenOCD Studio and RouteCore list folders
  through their own servers; the openFPGALoader Control Center, the pin configurator and the UI designer open the
  operating system's dialog. Each of them runs on the same computer as the Lab, so the paths are the same.

For contributors:

* Give an `<input>` a Browse button with `data-browse="file|dir|save|any"`. Add `data-ext=".elf,.hex"`,
  `data-base="project"` (or the selector of an input that holds the base folder) and
  `data-multiple` as needed. This works for inputs that scripts create later, too.
* From a script, call `pickPath({mode, ext, start, title, name})` from `browse.js`; it resolves to the
  chosen path, or to null if the user cancelled.
* The listing comes from `GET /api/fs?path=&kind=&ext=&hidden=` (`gui/filebrowse.py`), which
  refuses requests from other sites.
* `tests/mechatronics/test_lab_ui.py` fails when:
    * a path field has no Browse button;
    * a script asks for a path through `prompt()`;
    * a workspace tab has no workspace, or the other way round;
    * a button or field with an id is not used by any script;
    * a button without an id has no `data-*` attribute that a script listens for.

    Mark a field that only looks like a path with `data-nobrowse`.

## Architecture

| Piece | Role |
|---|---|
| `gui/document.py` | project file ↔ schematic graph; pins from plants, replay columns or binding files (Renode, Webots, ngspice) |
| `gui/parts.py` | parts library and `instantiate_part` |
| `gui/sources.py` | `FunctionGenerator`, `ServoPulseGenerator` plants |
| `gui/session.py` | `RunSession`: thread around `CoSimulationOrchestrator.iterate()`; pause, stop, real-time pacing, forced signals, metrics, CSV |
| `gui/server.py` | `ThreadingHTTPServer`; JSON API under `/api`, Server-Sent Events at `/api/stream` |
| `arduino_parts.py` | the Arduino bench: parts table, 3-D shapes, catalog file, Webots PROTOs and world |
| `gui/programmers.py` | OpenOCD Studio and the openFPGALoader Control Center as child processes (`/api/probe`, `/api/loader`) |
| `gui/filebrowse.py` | folder listings for the Browse buttons (`/api/fs`); `static/browse.js` is the picker |
| `gui/studio.py` | the Studio workspaces' API under `/api/studio` (catalog, assets, firmware, RF, sessions, telemetry, logs) |
| `gui/builder.py` | component builder: spec checks, expression whitelist, plant code generation, test run, parts folder |
| `devboards.py` | the bench's development boards as one-piece parts: board file, LEDs, buttons, console, demo firmware |
| `gui/pcbview.py` | Scan view, board-photo and board-files modes: read a board from photos (markings typed in by hand, SMD decoder) or from its Gerber/drill/placement/IPC-356/PDF files |
| `gui/scanview.py` | Scan view: schematic scan of uploaded or local files, pin and part positions for the overlay, import as a board |
| `gui/breadboard.py` | SPICE netlist parser, part types and palette, automatic breadboard layout, connectivity check, netlist export, `.breadboard.yaml` sidecars |
| `gui/static/` | `studio.js` (workspaces, activity and status bars, Studio pages), `builder.js` (component builder), `studio.css`; `app.js` (Design shell), `schematic.js` (SVG editor), `breadboard.js` (breadboard view), `scan.js` (scan view), `ops.js` (edit operations), `inspector.js`, `instruments.js`, `analyzer.js` (protocol analyzer) with `bytediff.js` (changes view), `scene3d.js` (flat-shaded canvas renderer) |

Two core changes support the Lab:

* `CoSimulationOrchestrator.iterate()` yields one row per macro step, and `run()` now uses it.
* `MechatronicProject.from_mapping()` builds a project from a parsed document.

**Security:** the API opens and writes project files and launches simulators, so the
server binds to 127.0.0.1 by default. It also refuses cross-origin POSTs and DELETEs, only writes
`.yaml` project files, and writes built parts only to the parts folder. Do not expose it on a network.

## Example: `rc-servo-lab.yaml`

This example runs without firmware. A square-wave angle command (±45°, 0.5 Hz) feeds
a software pulse generator, which drives the RC servo plant. A slider sets the arm load.
The scope shows command, angle and current, with a current meter, an angle gauge and a 3-D
servo alongside. Moving the load slider during a run makes the proportional servo droop.
A load above the 0.48 N·m stall torque back-drives it.

The firmware-in-the-loop version is `rc-servo-l476.yaml` ([RC_SERVO_L476.md](rc-servo-l476.md)).
It opens in the Lab the same way, and running it there gives the same metrics as the CLI.

## Tests

`tests/mechatronics/test_gui.py` covers:

* every example round-trips through the graph;
* pins derived from binding files;
* every library part instantiates;
* a graph built the way the GUI builds one runs and saves;
* forced signals and `iterate()`;
* run-session pause, stop and real-time pacing;
* function-generator waveforms;
* the HTTP API: open, run, stream, CSV, save-as with path rebasing, cross-origin and
  path-traversal refusal, and pin re-derivation.

`tests/mechatronics/test_lab_ui.py` keeps the page's controls honest:

* every workspace tab has a workspace;
* every control is wired up by a script;
* every path field, including those scripts build, has a Browse button;
* no script asks for a path through `prompt()`;
* the `/api/fs` listing filters and sorts as expected, and refuses other sites.

`tests/mechatronics/test_breadboard.py` covers the breadboard view:

* netlist parsing: models, continuations, subcircuits, `.control`;
* an automatic layout of every example netlist that matches it, with one lead per hole;
* opens, shorts and unplaced legs;
* export with changed, removed and added parts;
* sidecar files and the breadboard API;
* an ngspice run of `ir-curtain-channel.yaml`.
