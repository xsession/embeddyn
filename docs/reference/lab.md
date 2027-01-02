# embeddyn Lab: the interactive GUI

The Lab is a browser GUI for building and running mechatronic co-simulations,
using the same project files as the CLI. It takes ideas from these tools:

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
├──┬─ parts library ┬ Schematic│Breadboard│Circuit│Scan│3-D view│Split ───┬ inspector ─────────────────┤
│◫ │ Dev boards     │                                                      │ project / part / wire      │
│∿ │ My parts       │   parts with pins, wires, live values on the pins    │ parameters, options,       │
│⌁ │ Electrical     │                                                      │ pins, transforms           │
│▣ │ Mechanical …   │                                                      │                            │
│▷ ├────────────────┴──────────────────────────────────────────────────────┴────────────────────────────┤
│☰ │ Instruments │ Console │ Metrics │ DRC │ Runs │ Analyzer ⟲ replay ─── time cursor ─── follow · CSV       │
│＋│ [scope] [multimeter] [logic analyser] [gauge] [LED] [slider] [switch] …                              │
│≣ │                                                                                                      │
├──┴──────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ workspace · run state · t                       ● renode ● openocd ● gdb … · catalog 1968 · data folder   │
└─────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

The activity bar on the left switches **workspaces**. The first ten have keys: Alt+1 Design, Alt+2 Monitor, Alt+3
RF / EMC, Alt+4 Firmware RE, Alt+5 Emulation, Alt+6 Catalog, Alt+7 Builder, Alt+8 Pins, Alt+9 Logs and Alt+0 Settings;
the others (HDL, Debug probe, FPGA loader, Harness, Mechanical, States, UI, LEDs, Control, Bench) are a click.
Each workspace also has an introduction of its own: [The Lab, tab by tab](../lab/index.md). Every sidebar
can be resized (drag its inner edge) and folded to a thin strip (the ‹ › button on that edge, or a double-click on
it); the bottom dock folds to its tab row. Sizes and folds are kept per panel in the browser. The status bar shows the run, the tools
the Emulation workspace finds, the component catalog and the Studio data folder. At the right end of the top bar, the **sun / moon** button switches between the dark and the light theme (kept in the
browser; the framed tools and the Lab's other windows follow; plot areas stay dark) and the **gear** opens Settings. The theme is dark by default, flat and dense
(12 px text, monospace for values, one amber accent for focus and selection), for long sessions at a workstation.

Use **Windows** in the Lab toolbar to open **Schematic**, **3-D model**, or
**Analysis** in a separate browser window. You can move and resize each window
independently. The schematic window includes the parts library and inspector.
The analysis window includes instruments, console, metrics, and the analyzer.

The windows share the open project, live simulation, and time cursor. Use the
main Lab window to start or stop a run. The Lab session stays open when you
close a separate window. Closing the main window closes its separate windows.
If the browser blocks a window, allow pop-ups for the Lab address.

## Workspaces

| Workspace | What it does |
|---|---|
| **Design** | the schematic editor, breadboard, scan and 3-D views, inspector, instruments and analyzer (everything below) |
| **Monitor** | telemetry of an emulation session, live: zoom, two cursors, trigger with history, measurements ([Monitor](#monitor)); also as a bar plot, histogram, spectrum or logic view; filter expression and filter pipeline; test injection |
| **RF / EMC** | five modes. **Board**: fast traces, length matching and supplies of a KiCad board ([page](../lab/board.md)); API `GET /api/rfboard`, `POST /api/rfboard/act` with `{what, …}`. **Antennas and radar**: [antenna designer](../lab/antenna.md), beam-forming arrays, finding directions, dishes, rotating radars ([page](../lab/radar.md)). **Design**: draw an RF circuit, simulate its S-parameters, tune it against goals, synthesise filters and matching networks, power and load pull, envelope and Volterra, yield, a layout editor and files (with a KiCad plugin), radio system budgets (designs are `<id>.rf.yaml`; see [the RF / EMC tab](../lab/rf.md) and [Tutorial 14](../tutorials/rf-filter.md)). **Antenna and EMC**: microstrip patch seed from the stack-up, openEMS model export, Touchstone S11 / Smith chart / VSWR / bandwidth, tuning loop, FFT of waveforms or session channels with harmonic ladder; [measured spectra and the FCC limit lines](#limit-lines-and-measured-spectra); noise-source hints from the open project. **3-D field**: an RF layout, a patch or a noise source in a CAD design as an antenna study of [SolidCraft](../guides/mechanical-multiphysics.md) |
| **Firmware RE** | ELF (`.elf`, `.out`, `.axf`), TI COFF (`.out`), Intel HEX, UF2 and raw images: summary with facts and findings, memory map, sections, symbols, strings, disassembly, hex. See [Firmware RE workspace](#firmware-re-workspace) |
| **Emulation** | toolchain state; start and stop Renode, [OpenOCD](../tools/openocd.md) or native sessions with stored firmware, platform and script assets; a [console](#session-console) to pause, reset and type commands |
| **Catalog** | the component catalog: 500 displays, sensors and actuators (bus, tier, Renode class) 1,200 programming targets (the FPGAs, memory chips and microcontrollers that openFPGALoader and OpenOCD know) and the 397 parts of the [Arduino bench](#arduino-bench) with their 3-D shapes; library import; double-click a component to build a part from it, or open a programming target in its tool |
| **Builder** | the component builder (below) |
| **Pins** | the pin configurator (`externals/pin_configurator`): pin assignment, devicetree and `prj.conf`, clocks, peripherals, exports (below) |
| **HDL** | OpenHDL Designer (`externals/openhdl-designer`): components with bus interfaces and registers, designs, HDL generation, pin planner, simulation with waves, FPGA build flow (below) |
| **Harness** | RouteCore (`externals/route_core`): a wiring-harness editor; the schematic's parts and wires become a harness project. See [Harness workspace](#harness-workspace) |
| **Debug probe** | OpenOCD Studio (`externals/openocd/gui`): adapters, targets, flash, memory, registers, run control. See [Debug probe and FPGA loader workspaces](#debug-probe-and-fpga-loader-workspaces) |
| **FPGA loader** | openFPGALoader Control Center (`externals/openFPGALoader/gui`): programmers, chain detection, SRAM and flash loads. Same section |
| **Mechanical** | SolidCraft (`externals/solidcraft`): parametric 3-D CAD with assemblies and a Multiphysics workspace; the whole program in the tab; designs, their mass and studies, exports for the other engines. See [Mechanical workspace](#mechanical-workspace) |
| **Fan** | the blades, chamber walls and tongue of a blower with checks of size, balance and grid; its flow and noise simulated on the graphics card, compared at equal flow; a search that adds fans of its own. See [Quieter fan](../lab/fan.md) |
| **Computer** | System Monitor (`externals/system_monitor`): sensors, history, drivers, health, stability tests and benchmarks of this computer, served by the Lab under `/computer/`. See [Computer](../lab/computer.md) |
| **States** | CHSM (`externals/chsm`): state machines as a drawing and a linear statechart, with checks, simulation, code and a live view of the run. See [States workspace](#states-workspace) |
| **UI** | Universal UI Designer (`externals/astro_ui_designer`): a visual editor for operator panels and display screens. See [UI workspace](#ui-workspace) |
| **LEDs** | a controller for addressable LED chains (WS2812, SK6812, APA102, SK9822): effects, palettes, segments, presets and playlists, live on the project's chains, the firmware's frames, export as an Arduino sketch. See [LEDs workspace](#leds-workspace) |
| **Control** | design a controller for a plant (a template, a transfer function, a state space, a [motor](#motors) or one of your actuators): PID with IMC tuning, LQR, LQI, pole placement and a Kalman estimator; step response, margins and poles; code in Rust, TypeScript or C. See [Control workspace](#control-workspace) |
| **FPGA debug** | the design in an emulated FPGA, held at a clock while the whole run waits: signals, stop conditions, a record of the last clocks; for a processor inside it source, breakpoints, steps, registers, memory and a GDB server. See [FPGA debug](../lab/fpga-debug.md) |
| **Bench** | the test bench (`externals/pyontrust`): measurements of the real board, put beside the emulated runs. See [Bench workspace](#bench-workspace) |
| **Performance** | the firmware as a heat map: folders, files and functions, coloured by the instructions that the emulated core executed in them; code that never ran, who enters whom, counts for every source line, the load over time. See [Performance](../lab/performance.md) |
| **Power** | a tree of machine, subsystem, part and load with average, peak, energy and share, and a strip that says when; own efficiencies, ratings and loads. See [Power](../lab/power.md) |
| **Hardware** | what is plugged into the computer; real boards, microcontrollers, serial ports and CAN adapters as parts of a run, with ranges, safe values and arming by hand; a real part in the place of a simulated one and back; an Arduino sketch for the other end; the same at another computer of the VPN, with debugging and flashing there. See [Real hardware](../lab/hardware.md) and [Hardware at another computer](../lab/stations.md) |
| **Drone** | an FPV drone flown by keys, gamepad or radio transmitter: school, race, freestyle, free flight; a track builder with an autopilot that checks it, a workshop with rates and tune, telemetry in Liftoff's layout, Betaflight SITL. See [Drone](../lab/drone.md) |
| **Disc** | CDs, DVDs and Blu-rays from the laser pulse to the file: burning with calibration and buffer, quality, the read signal, scratches, contents, a zoom down to the marks; the drive for programs, virtual machines and other systems. See [Disc](../lab/disc.md) |
| **Floppy** | floppies from the magnetised spot to the file: contents, reading test, the signal of the head, magnets and dirt, sectors in bytes, images; the drive for programs, virtual machines and the desktop. See [Floppy](../lab/floppy.md) |
| **Cryo** | the stages, supports, wires, cooler and magnet of a cryostat with its cut drawn; temperatures, heat loads, quench, noise on signal lines, cool-down, material list, checks and the steps to build it; workshop drawings and DXF files of a closed 4 K cryostat. See [Cryogenics](../lab/cryo.md) |
| **Gears** | gears, ring gears, racks, planetary sets, bevel gears and pulleys for toothed and other belts, mounted on each other and running; speeds, forces, contact ratios; a search for teeth by speed and room; STL, STEP, DXF and SVG. See [Gears](../lab/gears.md) |
| **Watch** | the movement of a mechanical watch: train, mainspring, lever escapement, balance, hairspring, bridges and hands, running at any speed; rate, amplitude and beat error in six positions, power reserve, warmth; the stress and safety of teeth, arbors, springs and the balance in a knock (SolidCraft's solvers); a search for trains; the timing of a recorded watch; STL, STEP, DXF, SVG and a parts list. See [Watch](../lab/watch.md) |
| **Laser** | drawings for laser cutters and engravers on layers, their checks, the way and time of the head, G-code, and the machine itself over GRBL. See [Laser](../lab/laser.md) |
| **Slicer** | models on the plate of a 3-D printer, sliced by OrcaSlicer; its settings, painting, the layers, and printers in the network. See [Slicer](../lab/slicer.md) |
| **Hall** | the floor of a production hall with its machines, people, shifts, carts, programs, tools and orders; an estimate of time, tool use and costs from many runs, what a change would do, and one run to play back. See [Production hall](../lab/hall.md) |
| **Logs** | session logs filtered by session, level, source and text; live reading, the first error, [why a Cortex-M crashed](#logs-workspace); CSV export |
| **Settings** | [Lab settings](#settings) (saving locations, new projects, running, tools), "Local only", the Studio data folder, toolchain, downloads (Renode component models, catalog), keyboard |

These were the Local Studio's pages (`embeddyn.local`). The Lab serves their API itself under `/api/studio/...`
(`gui/studio.py`, same services and storage: `LocalStore`, `FirmwareAnalyzer`, `EmulationManager`, `TelemetryHub`,
`embeddyn.rf`), so no web framework is needed; the Studio starts on the first request. `embeddyn lab`, `run.sh`,
the installed `embeddyn-lab`, the desktop app, the service and the container all run the Lab
([deployment guide](../DEPLOYMENT_LOCAL.md)); `embeddyn studio run` still opens it too.

## Tools that set themselves up

The workspaces that frame another program (Pins, HDL, Harness, UI, Debug probe, FPGA loader, Bench, Mechanical) need
that program to be there: its submodule fetched, its packages installed, its page built. The Lab does this itself
(`gui/provision.py`); nobody is asked to run a command.

- **When.** With the Lab: every tool is started in the background when the Lab opens, and one that is not ready is
  set up first. Also when a workspace is opened and its tool is not running, and on **Start**. A tool you stopped
  with **Stop** stays stopped until you press **Start**.
- **What.** A missing submodule is fetched (`git submodule update --init`). A Node GUI is copied into a build folder
  of the Lab's own, its packages are installed as its lock file says, and it is built there; the checkout stays
  clean. It is built again when its source has changed. Python tools get their missing packages with `pip`, and
  what is already installed keeps its version. The FPGA loader also needs `openFPGALoader` itself: when it is
  nowhere on the computer, the Lab builds it with CMake. SolidCraft is built with `cargo` when its programs are
  missing.
- **Where.** `build/tools` in the checkout, or the folder in Settings › Saving locations › *Builds of the workspace
  tools* (`EMBEDDYN_TOOL_BUILDS`). A GUI named by its own variable (`OPENOCD_GUI_HOME`, `OPENHDL_DESIGNER_HOME`, …)
  is yours: the Lab runs it as it is and builds nothing.
- **What you see.** The workspace's state says *setting up: build it (3/4)…*, and the commands with their output are
  under **Process output**. One tool is set up at a time; the others say *waiting for another set-up…*. A first
  build takes a few minutes; later starts take seconds.
- **What it cannot do.** Install Node, Rust, CMake or Git themselves. When one is missing the Setup box names it;
  install it and press **Check again**.
- **Off.** Settings › Running › *Set up workspace tools by itself* (`EMBEDDYN_AUTO_SETUP=0`): the Lab then only says
  what is missing, with the command to run by hand.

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
5. **Add to the schematic** saves the part, places it and shows it there. Its parameters are in the inspector.

Parts can be exported and imported as their `.json` spec.

## Firmware RE workspace

![The Firmware RE workspace: an ELF's summary with its facts and findings](../images/lab-firmware.png)

**Firmware RE** (Alt+4) opens a firmware image and tells what is in it, without uploading it anywhere: the file goes
into the Studio data folder's content-addressed store (`assets/sha256/`), and the analysis runs in the Lab's own
process (`embeddyn/local/firmware.py`). [Lecture 23](../lectures/23-firmware-re/index.md) walks through it with an
example and a graded homework.

1. **Upload firmware** → **Store locally**: the file is stored by its SHA-256 and becomes a *firmware asset*. The
   same assets are offered to emulation sessions (Emulation workspace).
2. Pick the **Firmware asset** and, for a raw image only, a **Load address** (left empty, the best supported candidate is taken, see [below](#load-address-chip-and-register-names)) and an **Architecture**: `cortex_m0`, `cortex_m3`, `cortex_m4`,
   `cortex_m7` or `thumb` for any Cortex-M, `arm`, `arm64`, `riscv32`, `riscv64`, `x86`, `x86_64`, `x86_16`, `mips`, `ppc`, `avr` (vector table
   only). An ELF names its own machine.
3. **Analyze** stores the report next to the asset and shows it in nine tabs.

| Tab | What it shows |
|---|---|
| **Summary** | format, size, entropy (bits per byte; above 7.7 is flagged as compressed or encrypted), SHA-256; **Facts** (below); **Findings**; the container's full metadata as JSON (folded) |
| **Memory map** | the image by address, coloured by what each piece looks like: code, text, tables, erased, compressed or encrypted; a raw image's vector tables. It is a judgement by statistics, in pieces of 256 bytes or more |
| **Sections** | an ELF's sections: name, type, address, file offset, size and entropy |
| **Symbols** | an ELF's named symbols by address with size, binding and type (the linker's `$t`/`$d` markers and section entries are left out); a Thumb function's address is odd. For a raw Cortex-M image: the functions found by following calls from the vector table |
| **Strings** | ASCII and UTF-16LE strings of 4 or more characters with their file offset (the first 500) |
| **Peripherals** | which chips the code may be for, and every peripheral register it reads or writes at a fixed address, with the places. See [below](#load-address-chip-and-register-names) |
| **Disassembly** | every executable section of an ELF, or a raw image with an architecture, through Capstone (first 64 KiB of each section, 2,000 instructions) |
| **Hex** | the first 512 bytes of the file |

**Formats** are told from the content, not the file name: ELF (`\x7fELF`; also called `.out` or `.axf`), TI's older
COFF (`.out`), UF2 (its block magics), Intel HEX
(`:`-records), Motorola S-record, PE/COFF; anything else is a raw binary. The **Facts** per format:

- **ELF**: machine, entry address (an odd entry is Thumb code; the code starts one byte lower), what the code was
  disassembled as, class and byte order, sections with data, symbols and functions, and each `PT_LOAD` segment as
  load address → run address with its size in the file and in memory (`.data` is loaded from flash and copied to
  RAM at start-up, `.bss` takes memory but no file space). An ARM ELF is disassembled as Thumb when its entry or
  most of its functions are odd, as every Cortex-M image is.
- **TI COFF**: the processor, entry address, sections and symbols. ARM code is disassembled; for the C2000, C5000, C6000
  and MSP430 there is no disassembler here. The C2000 and C5400 count addresses in 16-bit words.
- **Intel HEX**: records, data bytes and the address ranges the data covers (end exclusive), with any record
  errors (checksums, lengths, extended address records).
- **UF2**: blocks (valid of declared, invalid), the address range and the family IDs.
- **Raw binary** with an ARM architecture: the vector table's word 0 (initial stack pointer) and word 1 (reset
  vector), and whether they are plausible (stack pointer in 0x10000000–0x60000000, reset vector not 0 or erased).
  Without an architecture the summary says to set one.

**Findings** are heuristics over the bytes: `password=`, `api_key`, `private key`, PEM armour, an unencrypted
`http://` URL, `telnet`, the word `debug`, and a high entropy. They point at something to look at, not a
vulnerability; a debug build's symbol names alone set the debug marker.

### Load address, chip and register names

These read Cortex-M code only. Every answer is a proposal with its reasons; you confirm it.

**Load address.** A raw file has no addresses, but the program in it is full of them. For each possible address the
Summary counts how many handlers in the vector table lead to code, and how many pointers hit the start of a function or
of a text. It lists up to five candidates. **Confirm** or **Load here** analyzes the file again at that address. A candidate with
weak evidence is listed but not used by itself. This also works for part of a program or a file with a header before
it, if enough pointers are left; a small file without its vectors often gives nothing.

**Chip.** The tab **Peripherals** compares the addresses that the code uses, the initial stack and the file's texts with
the Cortex-M chips that Renode has platform files for. Type the **Chip marking** when you can read it (markings read in the Scan
workspace are offered): it decides between chips of a family, which share most of their addresses. A chip outside
Renode's list cannot be proposed. Pressing a chip takes its peripheral names.

**Register names** come from the chip's SVD file, which is part of the vendor's device pack; vendors have their own licence
terms for it, and embeddyn brings none. Store it with **Upload firmware** and it is chosen under **SVD file of the chip**. The tab then lists each
register with its reads and writes; a place opens the **Disassembly** there, where a column says what is accessed and,
if known, the value written. The core's own registers (NVIC, SysTick, SCB) have names without a file.

Only addresses that the code itself holds are found. Drivers that keep the peripheral's address in a structure, as
STM32Cube's HAL does with its handles, access it through memory, and those accesses are not listed.

```bash
embeddyn studio peripherals firmware.bin [--base 0x08000000] [--marking STM32L476RG] [--svd chip.svd | --chip stm32l476] [--json]
```

API: `POST /api/studio/firmware/chip` with `{asset_id, architecture, base_address, svd_id, chip, marking}`.

**Compare by address** puts a second asset (**Compare with**) beside the first, whatever the two formats are: an ELF and
the raw image read back from the chip, a hex file and an older build. The tab **Compare** says whether they are the same
at every address, one is part of the other, or how many bytes differ. It shows where on a map, lists the differing ranges
with the function or section they lie in, and, for two ELFs, which functions changed, moved, came or went. Erased flash
(0xFF) counts as empty. A raw image without a load address is placed where the other one starts. API: `POST /api/studio/firmware/compare`.

The same report without the Lab, as JSON:

```bash
embeddyn studio analyze firmware.elf [--architecture cortex_m4] [--output report.json]
embeddyn studio compare firmware.elf readback.bin [--base-b 0x08000000] [--json]
```

The workspace needs the `studio` extra (`pyelftools` for ELF metadata, `capstone` for disassembly); without them
the summary still shows the format, strings, findings and the Intel HEX, UF2 and raw facts. API:
`POST /api/studio/assets` (upload), `POST /api/studio/firmware/analyze` with `{asset_id, architecture, base_address}`.

## Session console

**Console** in a session's row (Emulation workspace) shows its output as it comes and takes commands. For Renode the
buttons **Run**, **Pause**, **Reset**, **Where is it?** (the program counter) and **Peripherals** type the monitor
command that their tooltip names; any other goes into the line below. A native program gets the line on its standard
input. OpenOCD does not read its console: use the Debug probe workspace.

- **Load address** is for raw `.bin` files, which carry none. When the image starts with a Cortex-M vector table, the
  vector table offset is set as well, so it starts as on the chip.
- **Reset** loads the firmware again, because Renode empties the memory at a machine reset.
- **GDB port** lets a debugger connect: `target remote :3333`.

API: `POST /api/studio/sessions/<id>/input` with `{line}`; `load_address` and `gdb_port` in `POST /api/studio/sessions`.

## Logs workspace

**Live** reads new lines every second. **First error** goes to the oldest error of the list, since the later ones are
often only its result. With a **Firmware** chosen (an ELF with debug information), every code address in a line is
followed by its function and source line.

**Explain crash** looks for the last crash report in the chosen session: the text of Zephyr's fatal error handler, or
any output that names `CFSR`, `HFSR`, `PC` and `LR`. It says what the fault bits mean, what lies at the address that
was used (a peripheral whose clock is off is the usual case), and in which function and source line it stopped.
**Paste a report…** does the same for text from elsewhere, for example from the **Crash** page of the
[Debug probe workspace](#debug-probe-and-fpga-loader-workspaces), which reads the registers of a halted Cortex-M.

It says so when it cannot know: a Cortex-M0, M0+ or M23 has no fault status registers, and registers saved on a stack
that was not valid are marked as doubtful. An address outside the chosen firmware points at a wrong file.

API: `POST /api/studio/logs/explain` with `{text}` or `{session_id}`, and `{firmware_asset_id}`.

## Limit lines and measured spectra

In the RF / EMC workspace, **Limit line** offers the limits of the United States' rules: 47 CFR 15.107 (conducted) and
15.109 (radiated), class A and B, with detector and measuring set-up. The tables of CISPR 11, 25 and 32 are sold and
not included: enter them from your own copy as **Custom limit mask JSON**.

**Measured spectrum** reads the CSV of a spectrum analyzer or EMI receiver (frequency and level, after any preamble)
and holds every point against the line. **Correction** adds the loss of LISN, attenuator and cable, or the antenna
factor. A field strength limit (dBµV/m) is refused for a waveform or a trace in dBm, and the other way round.

A margin under 10 dB is shown as a warning, as a bench and a test house differ by several dB. None of this replaces a
measurement with the prescribed detector, bandwidth and site.

## Pins workspace

!!! info "The tool itself"
    What the tool can do on its own, how to build it and where its own documentation is: [Pin configurator](../tools/pin-configurator.md).

The pin configurator (the `externals/pin_configurator` submodule, a Flask application of its own) assigns pins with
conflict checks and generates the devicetree overlay, `prj.conf`, clock trees, peripheral and Kconfig settings and
Zephyr / Arduino / PlatformIO projects. The Lab runs it as a child process (`gui/pins.py`): it starts when the Lab starts (`--no-services` turns that off; **Start** then starts it) and picks a free
localhost port, runs its `run.py`, waits until `/api/boards` answers and shows it in the workspace's frame
(**⧉ Window** opens it in a browser window of its own). It stops with **Stop** or with the Lab. Its page calls
absolute `/api/...` paths, so it is framed rather than proxied.

![The Pins workspace: the pin configurator in the Lab](../images/lab-pins.png)

A violet dot marks everything that is **for Zephyr only**: whole workspaces (Peripherals, Interrupts, Modules, Protocols, the
catalog) and single buttons, such as *Write to Zephyr Project* and the `.overlay` and `prj.conf` tabs. What has no dot also
serves bare metal, Arduino and vendor projects. The title bar says it for the open workspace.

**Clock** is the one place for clocks. *Firmware project* draws the clock settings of an imported STM32CubeMX, MPLAB X or
C2000 project, and changes go back into its own files; *Zephyr overlay* makes a devicetree overlay and Kconfig lines. A
project that brings clock settings opens with them.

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

### The schematic's pins and the pin plan

**This project's chips** in the side panel has a card for every firmware node with pin signals. It lists each signal
with its pin in the schematic and its pin in the *plan*, a normal configurator project
(`pins/<project>-<node>.zpinproj` beside the project file; for a project not saved yet
`~/.local/share/embeddyn/pins`). A signal and a pin belong together by the pin's custom name.

| The last column | Meaning |
|---|---|
| agrees | the same pin on both sides |
| not planned | the plan does not have the signal yet: **Add to the plan** |
| pick a pin | the schematic only names a function (a timer channel, a UART) that several pins have; the choice writes it into the plan |
| use in schematic | the plan has the signal on another pin; the button changes the firmware binding and its port. A finished board (`board:`) has fixed wiring, so there it only says so |
| taken, function, missing | another signal is on that pin; the pin has another function; the package has no such pin |
| unlisted | the package data has nothing about that kind of function, so it cannot be checked |

**Make a pin plan** writes the pins that are clear and opens the plan in the configurator with the right package. A
plan is only added to: a pin that already has a name or a function there is never changed. Saving in the configurator
updates the comparison. If the configurator holds unsaved pins, it asks before it opens another plan. A chip
without a board package gets no comparison.

| Setting | Default |
|---|---|
| `PIN_CONFIGURATOR_HOME` | `externals/pin_configurator` of this checkout (`git submodule update --init externals/pin_configurator`) |
| `PIN_CONFIGURATOR_PYTHON` | the Lab's own Python, which then needs the `pins` extra: `pip install -e '.[pins]'` (Flask, Werkzeug, pdfplumber, requests, PyYAML; part of the studio, full and dev bootstrap profiles) |

API: `GET /api/pins[?refresh=1]` (status; `refresh` checks the modules again), `POST /api/pins/start`,
`POST /api/pins/stop`, `POST /api/pins/match {"parts": [...]}`.
`POST /api/pins/link {"graph"}` (every chip with its packages and the comparison), `POST /api/pins/plan {"graph",
"node", "package", "picks"}` (write the plan), `POST /api/pins/moved {"graph", "node", "signal"}` (the binding for a
moved pin; the page applies it).

## HDL workspace

!!! info "The tool itself"
    What the tool can do on its own, how to build it and where its own documentation is: [OpenHDL Designer](../tools/openhdl-designer.md) and [openFPGALoader](../tools/openfpgaloader.md).

OpenHDL Designer (the `externals/openhdl-designer` submodule, a Node application of its own) is an FPGA design
workbench: a library of components with bus interfaces, memory maps and registers, hierarchical designs wired bus to
bus, IP-XACT import and export, HDL and register bank generation, a pin planner (the [FPGA pins page](../tools/pin-configurator.md#fpga-pins) of the pin configurator) that reads and writes the vendors'
constraint files, simulation with a wave window, and a build flow (Yosys, nextpnr) with flow summary and netlist
viewer. Its **Debug** view runs a design on an emulator (the built bitstream decoded to a model) or on the
physical FPGA (openFPGALoader, with a generated probe to read and force pins); one switch changes the target. The
ECP5 image reader comes from `externals/renode/tools/fpga_emulator` when that is checked out. The Lab runs its built server as a child process (`gui/hdl.py`): it starts when the Lab starts (`--no-services` turns that off; **Start** then starts it) and picks a free localhost port and
shows the designer in the workspace; it stops with the Lab. **Open in** chooses the view it starts in, **Project**
opens one of the designer's saved projects, **Setup** shows the setup panel again.

![The HDL workspace: OpenHDL Designer with a design's block diagram](../images/lab-hdl.png)

**⇢ Use in the Lab** makes the chosen project the FPGA of the FPGA dev boards (F28069M + Spartan-6) dropped from
then on: the Lab fetches the project and its generated HDL from the designer and writes them, with a model
description, into `emulation/` next to the project (`POST /api/hdl/emulation`, `POST /api/hdl/projects`). The
model is compiled with Verilator at the first run. [An FPGA beside an MCU on SPI](../guides/fpga-mcu-spi.md)
walks through it.

**Write generated files** (the designer's File menu or HDL workspace) writes the HDL into the project's own folder
under `OPENHDL_DATA`: `<project>/<Output directory>`, where *Output directory* is a setting of the designer's Project
workspace (`generated` when empty) that cannot leave the project folder.

It has to be built once (Node 20 or newer); [the Lab does that itself](#tools-that-set-themselves-up) the first time it is started. By hand, in its folder: `corepack pnpm install && corepack pnpm build`. The side
panel says what is missing.

| Variable | Default |
| --- | --- |
| `OPENHDL_DESIGNER_HOME` | a built copy at `~/.local/share/embeddyn/openhdl-designer` (a folder or a link to one), else `externals/openhdl-designer` of this checkout |
| `OPENHDL_NODE` | `node` from the path |
| `OPENHDL_DATA` | `~/.local/share/embeddyn/openhdl` (its projects and work folders) |
| `OSS_CAD_SUITE_ROOT` | none: simulation and the build flow then use the tools on the path |

API: `GET /api/hdl[?refresh=1]` (status; `refresh` looks for Node and the build again), `POST /api/hdl/start`,
`POST /api/hdl/stop`.

**Lint** in the designer's message panel checks the generated sources with Verilator (widths, latches, unused and
undriven signals) and VHDL with GHDL (syntax only); **on save** does it at every save.

**Clock crossings** (Build workspace) lists every path from one clock to another in the synthesised design, with what
protects it: two registers, a reset synchroniser, a held bus, a memory; or a problem, such as logic or a single register
between two clocks. It judges the structure only and does not know your timing constraints.

## Harness workspace

!!! info "The tool itself"
    What the tool can do on its own, how to build it and where its own documentation is: [RouteCore](../tools/routecore.md).

RouteCore Offline Studio (the `externals/route_core` submodule, a Node application of its own) is a wiring-harness
editor: connectors and devices with pin banks, wires and cables with routing patterns and colours, bundles, a 3-D
spatial view, BOM, formboard, revisions and exports, with a project in one SQLite `.routecore` file. The Lab runs
its server as a child process (`gui/harness.py`): it starts when the Lab starts (`--no-services` turns that off; **Start** then starts it) and picks a free localhost port and shows the studio in the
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

### Real connectors, cables and the BOM

RouteCore is also the place for real parts. Its **parts store** (the `part` table of its application database, beside
the libraries) holds a catalogue of real mating families, written for RouteCore from the manufacturers' numbering
schemes: JST PH, XH, SH (Qwiic / STEMMA QT), GH and VH; Molex PicoBlade, KK 254, Micro-Fit 3.0 (one and two rows) and
Mini-Fit Jr.; TE Deutsch DT (with wedgelocks); Phoenix Contact MSTB 2,5 5.08 pluggable terminal blocks; Würth WR-PHD
2.54 pin headers; plus their crimp contacts, Phoenix ferrules, UL1007/UL1015 hook-up wire (Alpha Wire 3050/3051),
Belden 9841 and 3105A twisted pairs and 3M 3365 flat cable. A connector records its family, pins, rows, pitch,
gender, board or cable mount, rating, the parts it **mates** with, the **crimp contact** it takes and the wire gauges
that contact takes, and links its datasheet. Numbers built from a scheme are marked so (`checked: scheme`): check them
in the datasheet before ordering. The catalogue's connectors and cables are also in RouteCore's Library tab, ready to
place, and a placed component with a part number shows its mates, contacts, datasheet and where it is used.

**Board connectors.** A board says what is on its edge in its `board.yaml`:

```yaml
connectors:
  - {id: J1, label: Valve servo, mpn: B3B-XH-A, manufacturer: JST, at: [20, 73.5], pins: {1: valve, 2: 5V, 3: GND}}
  - {id: J3, label: Remote start/stop, mpn: B4B-PH-K-S, manufacturer: JST, pins: {1: start, 2: stop, 3: GND, 4: 3V3}}
```

`mpn` is the header on the board; a pin carries one of the board's signals (a part id or a microcontroller pin, as
in `parts`) or a net such as GND. For RouteCore's 3-D bench, `at` is the connector's middle on the board in mm, from the
top left corner; `faces` is where its plug comes out (`up`, the default, or `left`, `right`, `top`, `bottom`), and `turn`
turns it, in degrees. A connector without `at` is put at the front edge and marked as assumed. `examples/mechatronics/boards/motion_panel` has three. The board's inspector on the
schematic lists them, each with a **harness ⇢** link.

**Side panel.** **Panel** shows it beside RouteCore, with three tabs:

| Tab | What it does |
|---|---|
| Setup | where RouteCore and Node are, and the process output |
| Connectors | every board connector of the open project: the header from the catalogue (family, pitch, pins, datasheet), then **Plug** (the housings that mate with it), **Contact** (the plug's crimp contacts), **Wire** (the wires and cables whose gauge that contact takes) and **Length** per wire. The choices are saved in the project (`metadata.harness.connectors["<node>/<J>"]`) |
| BOM | the bill of materials of the open project, searchable, with **CSV ⤓** |

**⇢ Harness from the schematic** then gives each board connector a **plug**: a connector component `P_<node>_<J>`
with the chosen (else the first mating) housing as its part number and the contact, and the ports the connector
carries move from the board onto the plug's pins, so the wires run from the plug and carry the chosen wire part and
cut length.

**BOM.** One BOM per Lab project (the assembly, named like the project) in RouteCore's store, from two origins that are
replaced each on its own:

| Origin | Lines |
|---|---|
| `embeddyn` (sent by the Lab) | a dev board of the list as bought; your own board as its PCB, its microcontroller or FPGA (maker from the part number), each part on it (its chip: `chip`, the controller the part kind names such as SSD1306, or `mpn`/`manufacturer` written on the part) and each connector; a display module; any node whose settings or spec carry `bom: {mpn, manufacturer, description, package, quantity}`. Simulation-only nodes are left out |
| `harness` (made by RouteCore from the open harness of that project) | each component with a part number (not the Lab's own nodes), the crimp contacts of its wired pins, its accessories (DT wedgelocks), and the wire by length per wire part, in metres |

Rows are grouped per part (quantities added, references listed): item, quantity, unit, references, kind, maker, MPN,
name, description, package, supplier, supplier PN, datasheet, origin. The CSV has the same columns.

**Links, both ways.** Every BOM line and every component the Lab puts into a harness carries links back:

| Link | Opens |
|---|---|
| Schematic | the Design workspace with that node selected |
| Board editor | the board in the "+ Board" editor (own boards) |
| Harness / harness ⇢ | the Cables tab at that connector, and its plug selected in RouteCore |
| Display editor, UI designer | the display module, and the UI workspace (Universal UI Designer) |
| 3-D | the Mechanical workspace (SolidCraft) |
| Pins, HDL | the pin configurator (microcontroller boards), the HDL workspace (FPGA boards) |
| Harness (RouteCore) | the component or wire selected in the RouteCore frame |

In RouteCore a component's or wire's **Links** buttons send the link to the Lab (`postMessage` to the frame's
parent, `routecore:link`); the Lab selects in RouteCore with `postMessage({type: "embeddyn:select", select:
"component:P_b1_J1"})` or the studio's address `?select=component:P_b1_J1`.

API (the Lab passes on to RouteCore, which starts when needed): `GET /api/harness/connectors?board=ID` (a board's
connectors, without RouteCore), `GET /api/harness/parts?q&kind&family&mates&pins`, `GET /api/harness/part?id=MPN`,
`POST /api/harness/plan` with `{graph}` (connectors with mates, contacts and fitting wires),
`POST /api/harness/bom` with `{graph}` (send the project's lines, add the harness's, answer the whole BOM),
`GET /api/harness/bom[?assembly=NAME&q=]`, `GET /api/harness/bom.csv?assembly=NAME`. RouteCore's own:
`/api/parts`, `/api/parts/{id or MPN}`, `/api/bom`, `/api/bom/{assembly}` (GET, PUT `{origin, lines}`, DELETE),
`/api/bom/{assembly}.csv`, `POST /api/bom/{assembly}/harness`; described in its `docs/AUTOMATION.md`.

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

Each GUI needs its build, which is not in the submodule; [the Lab makes it itself](#tools-that-set-themselves-up) the first time the tool is started. By hand, in its `gui/` folder: `npm ci && npm run build` (Node 20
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

The probe's **Crash** page tells why a Cortex-M stopped in a fault handler: it halts the core, reads the fault status
registers and finds the registers the processor saved, on the right one of its two stacks. It only reads. Halting
leaves motors and power stages in their last state, and a reset before reading clears the fault registers.

The loader reads the image file before a load: part, design, date, IDCODE, whether it is encrypted or compressed, and
the SHA-256, for Xilinx (`.bit`, `.bin`, `.mcs`), Lattice ECP5 and Gowin files. When step 1 found a chip and the image
was built for another one, **Run** is blocked. **Why did it not start?** (Diagnostics) reads the status register of a
Xilinx 7-series FPGA and says why DONE is low: wrong chip, damaged image, mode pins, empty flash, a held `INIT_B`.

## Bench workspace

The test bench ([pyontrust](../tools/pyontrust.md)) runs as a child process of the Lab and shows in a frame. Its
measurements of the real board are listed on the left. **To Runs…** gives their columns the names of the project's
signals and puts them into **Runs**, beside the emulated runs; **From a CSV file…** does so for other instruments.
Variables, API and test profiles are on the tool's page.

The left panel starts with the path **from the bench to a comparison**: set up, start the bench, measure, bring it into
Runs, compare. Steps that are done are ticked, and the next one says what to do. Before the bench is started, the page
shows how the measured and the emulated board meet in Runs, and what each of the bench's tools is for; a tool whose
optional Python module is not installed is marked with the module it needs.

Inside the Lab the bench is drawn with the Lab's colours, corners and control sizes
(`gateway/web/shell/host-theme.css` in pyontrust, switched on by the `theme` the Lab gives every tool it frames). On its
own, pyontrust keeps its own look.

## Mechanical workspace

!!! info "The tool itself"
    What the tool can do on its own, how to build it and where its own documentation is: [SolidCraft](../tools/solidcraft.md) and [SolidCraft Multiphysics](../tools/solidcraft-multiphysics.md).

SolidCraft (the `externals/solidcraft` submodule, a Rust application of its own) is a parametric 3-D CAD program:
sketches and features on a timeline, assemblies with joints and motion studies, sheet metal, STEP and mesh exchange.
This fork adds a **Multiphysics** workspace whose studies are saved in the design file. The workspace holds the whole
program, compiled for the browser (WebGPU, or WebGL 2), with a side panel of the Lab's own beside it; the native
window is there too. The guide
[Mechanical design and physical simulation](../guides/mechanical-multiphysics.md) walks through it.

![SolidCraft in the Mechanical workspace, with the designs and the measures beside it](../images/lab-mechanical.png)

| Control | What it does |
|---|---|
| **Designs** | the `.sc` designs and STEP files of the designs folder; picking one opens it in SolidCraft in the tab and shows its bodies, volume, surface, mass, parameters and Multiphysics studies with their runs; **●** marks unsaved changes. **Open**, **Save** and **Save As** in SolidCraft work on this folder |
| **Run**, **Stop** | solves a study of the design on this computer and keeps the results in it (save first) |
| **Side panel** | shows or hides the Lab's panel |
| **＋ New design**, **Add file…** | an empty design, or a copy of a design or STEP file from this computer |
| **Own window** | starts SolidCraft's native window on the design, with the companion flow solver named so that studies run; **■ Close window** stops it |
| **Export for the other engines** | STEP, GLB and STL (geometry and meshes), URDF, SDF and MJCF (links and joints for Webots, Gazebo and MuJoCo), and the analysis snapshot (a welded mesh per body with named faces, materials and parameters) into `exports/<design>/` |

The program in the tab is served under `/cad/` and reads and writes designs through `GET` and `POST
/api/mechanical/file?name=`: the file's version travels as `ETag` and `If-Match`, and a save made from an older version
is refused (409), so a change made elsewhere is never written over. What the side panel shows comes from the headless
`solidcraft-cli`. While the native
window is open the Lab can also talk to it over SolidCraft's control channel (JSON lines on localhost, a token per
launch): `POST /api/mechanical/request` with `{method, params}`, for example `document.inspect` or
`engine.execute` with a command.

| Variable | Default |
|---|---|
| `SOLIDCRAFT_HOME` | `externals/solidcraft` of this checkout, built there |
| `SOLIDCRAFT_APP`, `SOLIDCRAFT_CLI`, `SOLIDCRAFT_CFD_SOLVE` | the programs in that tree's `target/release` (the solver in `target-gpu/release`, else in `companion/cfd-solvers-rs/target/release`), else from the path |
| `SOLIDCRAFT_WEB` | the browser edition the Lab builds in `build/tools/solidcraft-web/site` |
| `EMBEDDYN_MECHANICAL_HOME` | `~/.local/share/embeddyn/mechanical` (the designs and their exports) |

The Lab builds what is missing by itself: the native programs, then the browser edition (`gui/solidcraft_web.py`). The
latter needs `wasm-bindgen` in the version of SolidCraft's `Cargo.lock`; when it is not on the path, its release (12 MB,
from its GitHub page) is fetched once into the Lab's own tool folder and checked against its SHA-256. By hand, the native
part is built in its folder with Rust 1.95 or newer: `cargo build --release -p solidcraft -p solidcraft-cli`, and
the solver as in [The solver on the graphics card](../guides/mechanical-multiphysics.md#the-solver-on-the-graphics-card). The submodule
is large (about 20,000 files); a checkout elsewhere works as well when `SOLIDCRAFT_HOME` names it.

The API: `GET /api/mechanical` (status and designs), `GET /api/mechanical/preview?name=`, and `POST
/api/mechanical/new`, `add`, `inspect`, `export`, `open`, `close`, `web` (build the browser edition) and `request`. From Python:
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

## Display modules on the schematic

A display module made in **＋ Add component…**, **Display module** is a part of its own in the schematic's library, under **Displays**: drop it
and it shows a screen card. Its controller and pins belong to a microcontroller, so the screen comes alive on a board.
Select it and press **Put on a board…** (the display editor has the same button, beside Save and on every module):
choose one of your boards, a board Renode knows or a new one; the board editor opens with the module added. Wire its
pins there and press **Save and add to the schematic**: the board is placed, and the screen you dropped is wired to
the board's frames, in place of the display card a board brings along.

## Settings

The Settings workspace (Alt+0) starts with **Lab settings**, kept in `lab-settings.yaml` in the Lab's data folder.
Empty means the default, which the page shows; ↺ goes back to it.

![Lab settings: saving locations, new projects, running and tools](../images/lab-settings.png)

- **Saving locations:** where projects are started and saved, and the folders of own boards, display modules,
  actuators, Renode emulations, control designs, Builder parts, LED layouts, datasheets, the board-download and FPGA caches, and the Harness (RouteCore)
  data.
- **New projects:** the time step and run length **New** gives a project.
- **Running:** real time, speed and mock hardware as the toolbar starts, and whether the workspace services start
  with the Lab.
- **Tools:** Renode, OpenOCD, GDB, Arm GCC, Node.js, ngspice and Webots.

Most settings are the environment variables embeddyn already reads (`EMBEDDYN_BOARDS_DIR`, `RENODE_BIN` …; hover a
name to see which). **Save settings** sets them for the running Lab, so the next board, run or tool goes by them; a
tool or service already running keeps what it had. A variable set before the Lab started wins over the file, and the
page shows it as set by the environment.

## AI assistant

**AI** in the toolbar (Alt+A) opens a panel in which a language model works on the open project; see [AI assistant](../lab/assistant.md).

- **Code:** `embeddyn/agents/workbench.py` (the tools), `assistant.py` (the conversation), `llm.py` (the providers and their settings),
  `llama.py` (llama.cpp run by the Lab), `gui/static/ai.js` (the panel and the settings card).
- **API:** `POST /api/ai` with `do`: `ask` (`text`, `graph`), `poll` (`since`, `graph_since`), `stop`, `clear`, `settings`, `save`, `test`,
  `models`, `nearby`, `llama`, `llama-start`, `llama-stop`, `llama-builds`, `llama-get-engine`, `llama-get-model`, `llama-cancel`.
- **Settings:** `ai.json` in the Lab's data folder, readable by its owner only. `ANTHROPIC_API_KEY` is used if no Claude key is saved.
- **Files of the Lab's own llama.cpp:** `models/` in the data folder unless another folder is set; downloaded builds are in `llama.cpp/` in it.
- **Limits:** 40 steps for a question (setting), 9,000 characters for one tool result, the same call at most twice without a change. When the
  conversation reaches 72 % of the context, old tool results are dropped first, then whole old questions.

The same tools are an MCP server for other agents: [the Lab's tools for agents](../guides/agent-kit-lab.md).

## Renode emulations of your own

**＋ Add component…**, **Emulation** (above the parts list) makes a schematic component out of a Renode emulation. You choose:

- **What Renode runs:** a chip or board of Renode's tree (type to search, e.g. `cpus/st/stm32l476`), a `.repl` of your
  own (it may `using` Renode's), or a `.resc` script of your own. Plus the machine's name, the quantum and monitor lines
  run after the platform is loaded.
- **The firmware:** an `.elf`, `.hex` or `.bin` (a `.bin` with its load address).
- **The signals**, each a pin of the part:

| What | Where | Direction |
|---|---|---|
| digital output | a pin: `PA5`, `P0.13`, or `gpioPortA 5` | out |
| PWM duty (0..1) | a pin | out |
| pulse width (s; RC servo, ESC) | a pin, with a timeout | out |
| digital input (button, switch) | a pin; *inverted* for active low | in |
| analog input (V) | `adc1 5`, or a pin whose channel is known | in |
| variable or register, read / written | a variable of the ELF (`speed`, a field as `tm+16`) or an address; its format (`float32`, `int16` …) and scale | out / in |
| encoder A/B(/Z) pins, hall U/V/W pins | the pins by commas (`PA0, PA1`, a third for the index with *index every*); the signal is the encoder part's count | in |
| console | a UART: what the firmware prints comes out as events | out |

The right column lists the platform's peripherals and the firmware's global variables: click one to assign it.
Every signal is checked against the platform file and the ELF as you type: a pin the chip lacks, a variable the
firmware does not have, a field past the end of its struct, a `.bin` without its address. **Try in Renode** loads the
platform and firmware in Renode alone, runs half a second and shows the variables' values and the console.

It is saved as `<id>.emulation.yaml` in your `emulations/` folder (or a private library's;
`$EMBEDDYN_EMULATIONS_DIR`, or Settings → Saving locations). **Add to the schematic** puts it among
the *Controllers* as `emulation_<id>`: Renode launched with a script made from it, in step with the rest of the project.
Its inspector has **Edit the emulation**; saving an edit updates the instances already on the schematic. The example
`examples/mechatronics/emulations/rc_servo_l476.emulation.yaml` assigns the RC-servo firmware's ADC inputs, servo pulse,
fault LED and setpoint.

## Actuators of your own

**＋ Add component…**, **Actuator** (above the parts list) designs an actuator from its datasheet values: a servo, a DC gearmotor, a
stepper, a linear actuator, a push-pull solenoid, or one of the [motors](#motors): a BLDC, a synchronous motor (PMSM),
an induction motor, a vibration motor (ERM or LRA) or an ultrasonic motor. Start from the closest of those and change
the values:

![The actuator designer with the induction motor template: speed, position and current as you type](../images/lab-actuator-designer.png)

| Value | Rotary | Linear |
|---|---|---|
| no-load speed | rpm | mm/s |
| stall torque / force | N·m | N |
| stall current | A | A |
| inertia / moving mass (what moves, at the output) | kg·m² | kg |
| friction (viscous) | N·m·s/rad | N·s/m |
| limits (end stops: a servo's travel, a solenoid's stroke) | ° | mm |

The model is the usual permanent-magnet motor without its inductance (`plants.ActuatorModel`): the stall values at the
voltage give the winding resistance and torque constant, the no-load speed the back-EMF. *Model* picks what drives
it: a duty (DC motor), a target position (servo, stepper: whole steps at most at the no-load speed, slipping when the
load passes the holding torque) or on/off (solenoid, with a return spring). The page runs it as you type: full on, a
step to ¾ of its travel or pulled in and let go, with its position, speed and current over time and its top speed,
peak current and settling time.

The motor models are the motors' (`motors.py`), with their parameters worked out from the datasheet values:

| Model | Datasheet values | What is worked out |
|---|---|---|
| BLDC | voltage, no-load speed, stall current, pole pairs, phase inductance | back-EMF constant from the no-load speed, phase resistance from the stall current (two phases conduct) |
| PMSM | DC bus voltage, no-load speed, current limit (peak), pole pairs, phase resistance and inductance | magnet flux from the no-load speed at V/√3 a phase; the FOC loop's current limit |
| Induction | line voltage, rated frequency, pole pairs, rated speed, torque and current | the equivalent circuit, solved so that the model runs at the rated speed under the rated torque drawing the rated current |
| ERM | voltage, no-load speed, stall current, eccentric mass and radius, the body it shakes | a small DC motor; the shake m r ω² |
| LRA | drive (V rms), resonance, Q, coil resistance, moving mass, acceleration (g) in a test body | the coil constant that gives that acceleration at resonance |
| Ultrasonic | drive (V rms), working frequency, Q, no-load speed, maximum and holding torque | the resonance that puts the working frequency half a bandwidth above the speed's peak, the speed and torque there |

On the schematic a motor actuator is its motor part with those values, its pins its drive's (change the drive in the
inspector).

It is saved as `<id>.actuator.yaml` in your `actuators/` folder (or a private library's), and used two ways:

- **On the schematic** (**Add to the schematic**, or *Actuators* in the parts list): the model with its values. Inputs
  `command`, `load` and `supply`; outputs `position`, `speed`, `current`, `effort`, `power`, `at_limit` and
  `si_position` (rad or m, for the 3-D bodies).
- **On a board** (**Put on a board…**, or the part kind `actuator:<id>` in the board editor): *Driven by* is the part
  kind Renode emulates (an RC servo, a DC motor on an H-bridge, a stepper, a relay …). Its options that follow from the
  values are filled in, such as a servo's range or a motor's supply and rpm. The actuator's wires name the drive's pins.
  A linear actuator is its motor there, with its speed in rpm.

## Screens of displays (LVGL)

A display on a board (a display module, or a plain controller part such as an ILI9341, ST7789, SSD1306 or SH1106)
gets its screen designed here and run on the emulated board. In the board editor, select the display and press
**Design the screen (LVGL)…**:

1. The Lab makes the screen's folder: `screens/<part>` next to a saved board's `board.yaml`, else
   `<data folder>/screens/<board>/<part>`. It holds `embeddyn-display.json` (size, controller, touch and the wiring
   taken from the board), the design `screen.astro-ui.json`, and `ui.c` / `ui.h`.
2. The UI workspace opens the designer on it in display mode: the canvas is the glass at its real size in pixels,
   and the palette has an **LVGL** group (slider, bar, arc, switch, spinner, LED, roller, dropdown) next to labels,
   buttons, check boxes and text fields. **Save** writes the design and generates `ui.c` / `ui.h`: `build_ui(parent)`
   in LVGL 9 calls, with a handle `ui_<name>` for every widget.
3. The column beside the designer shows **LVGL draws**: the screen compiled with LVGL on this computer and drawn at
   the panel's size, again after every save. **Build & run on the board** builds the firmware for the board's chip
   (LVGL, the panel and touch drivers, `ui.c` and any other `.c` file of the folder), runs the board in Renode and
   shows **On the emulated board**: what its display model shows, pixel for pixel the same picture.
4. **Use on the board** returns to the board editor with that firmware as the board's firmware; **Try in Renode**
   runs it and **Save** keeps it with the board, where the board's card in a project shows the screen live and
   takes touches.

Your own code goes in other `.c` files of the folder: the designer never touches them, and `ui_ready()`, if one of
them defines it, runs once the screen is built (attach events to the `ui_*` widgets there).

The firmware covers STM32F4 chips with SPI panels (ILI9341, ST7789), I²C OLEDs (SSD1306, SH1106) and the FT6206 /
CST816 touch controllers for now; for other chips and panels the screen can still be designed and drawn, and the
column says what is missing. Drawing needs the LVGL sources and `cc`; building needs `arm-none-eabi-gcc` (or
`ARM_GCC`; without a C library of its own, embeddyn's small one is used) and Renode. LVGL is compiled once per
setting and kept in `<data folder>/cache/lvgl`.

| Variable | Default |
|---|---|
| `EMBEDDYN_LVGL` (or `LVGL_HOME`) | `<data folder>/lvgl`: an LVGL 9 source tree (not shipped with embeddyn) |
| `ARM_GCC` | `arm-none-eabi-gcc` from the path |

The API: `POST /api/lvgl/design` with `{board, part, files, folder}`, `POST /api/lvgl/screen`, `render` and `run`
with `{folder}`.

## LEDs workspace

A task-by-task walk-through with pictures is the guide [Light shows on addressable LEDs](../guides/leds.md).

A controller for addressable LED chains, the kind of light show a WS2812 strip, ring or matrix runs on a hobby or
product board. It lights the chains of the project: the NeoPixel and DotStar parts of the
[Arduino bench](#arduino-bench) catalog (`CHAINS` in `arduino_parts.py`), the same ones the 3-D view and the bench draw.

![The LEDs workspace: an effect, its palette and the chain live](../images/lab-leds.png)

| Part of the toolbar | What it does |
|---|---|
| **Chain** | a chain part on the schematic (an *Arduino part* whose `component` is a chain), any chain part of the catalog, or a strip, ring or matrix of any size (a matrix's wiring: see *Matrix* below). The LEDs sit where they sit on the part: LED *n* is the primitive with `"px": n` of its 3-D shape, so a ring is a circle and the 8 × 8 matrix a grid |
| **Show** | *Effects* (made here) or *The run's frames*: what the emulated firmware sent to the chain in the latest run |
| ⏻ and ☀ | light on or off, master brightness |
| **Export…** | the show, or a playlist, as firmware (below) |

**Matrix** (shown for a matrix) says how the chain runs through it, seen from the LED side:

| Field | What it sets |
|---|---|
| Size | columns × rows; *LEDs* shows how many that makes |
| Data in | the corner where the data line comes in: LED 0 |
| Runs | along the rows or down the columns |
| Zigzag | on: every other line runs back (serpentine, as flexible panels are wired); off: progressive, every line starts on the same side |
| Data out | the corner where the data line goes out after the last LED, to the next panel. Only corners this *Data in* can reach are offered; choosing one sets *Runs* and *Zigzag* to match |

**Panels**: a large matrix made of several panels in one chain, the data out of one panel wired to the data in of the
next. Set the panel size and how many panels across × down. The *Panel order* fields then say how the chain goes from
panel to panel, just as for LEDs in one panel: the *First panel* (corner of the panel grid), *Panels run* along the rows
or down the columns of panels, *Zigzag* (every other line of panels runs back). All panels are wired alike. A panel
mounted otherwise (turned or flipped) gets a wiring of its own: pick it in *Wiring inside ▸ Of* (or click it in the
preview), then set its *Data in*, *Runs*, *Zigzag* or *Data out*. **Like the others** undoes that.

The preview draws the data line through the LEDs, with **DATA IN** and **DATA OUT** at its ends. Panels have an outline
and their number in the chain (`*`: a wiring of its own). The dashed lines are the wires from one panel's data out to
the next panel's data in, so a long jump shows up at once. On a matrix part of the schematic the wiring is saved in the
part's settings, and the inspector shows them too: `cols`, `rows` (of one panel), `data_in`, `runs`, `zigzag`,
`panels_x`, `panels_y`, `panel_in`, `panel_runs`, `panel_zigzag` and `panel_wiring`. `panel_wiring` names the panels
wired otherwise by their column and row in the panel grid, counted from 0: `1,0=bottom-right columns zigzag;
0,1=top-left`. The 3-D view then draws the part at that size, with each LED of the chain where the wiring puts it, so the
firmware's frames light the right places. Without these settings a part keeps the wiring of its 3-D shape: the
catalog's 8 × 8 matrix runs along the rows from the top left, progressive. For a catalog part that is not on the
schematic, and for a matrix of your own (Chain ▸ *Strip, ring or matrix of my own*, Matrix), the wiring is only tried in
the workspace. The Renode model of the chain (`Parts.WS2812`, `count`) must have as many LEDs as the matrix.

```yaml
# one 16 x 16 panel, data in at the bottom right, up the columns in zigzag
settings: {component: neopixel-matrix-8x8, cols: 16, rows: 16, data_in: bottom-right, runs: columns, zigzag: true}
```

```yaml
# four 8 x 8 panels in a square, chained in zigzag; the panel at top right is mounted turned round
settings: {component: neopixel-matrix-8x8, panels_x: 2, panels_y: 2, panel_zigzag: true, panel_wiring: "1,0=bottom-right"}
```

The 3-D view draws one board per panel. With panels the Renode chain needs all their LEDs: `count` is panel LEDs ×
panels. Exported sketches play the frames in chain order across all panels.

### Build: capacitors, diffuser and joints

A matrix also gets a **Build** group: the mechanics of one module, the same for every panel of a set. On a schematic
part they are saved in its settings (the first change writes them all); on a catalog part or a matrix of my own they
are tried in the workspace only.

| Field | Settings | What it is |
|-------|----------|------------|
| Look | – | what the preview shows: *LEDs and wiring*, *through the diffuser* (the light on the sheet, from the frames), or *parts and joints* (LEDs, capacitors, walls with their notches in orange, joint posts, module edges) |
| Pitch, LED | `pitch`, `led_package` | distance between LED centres (a catalog part's own by default) and the LED package: 5050, 3535, 2020 |
| Capacitor at each LED | `caps`, `cap_side`, `cap_x`, `cap_y`, `cap_turn` | size (0402, 0603, 0805, 1206, or none), LED side or back, where its centre is from the LED's centre (x right, y down; default just below the LED), long side up and down |
| Diffuser | `diffuser`, `diffuser_gap`, `diffuser_sheet`, `diffuser_material` | a sheet at a distance from the panel, its thickness, and the material: opal acrylic, frosted, paper / fabric, clear |
| Grid walls | `grid`, `grid_wall`, `clearance` | walls between the LEDs as high as the gap, so every LED lights its own square; wall thickness; clearance around parts |
| Joints | `joints`, `joint_every`, `boss`, `hole` | posts where the walls cross, every *n* LEDs: **screw posts** (inner crossings, a hole into a back frame), **tab and slot** or **magnets** (on the module edges, half a post on each module: tab on the right and bottom edges, slot on the left and top; N magnets right and bottom, S left and top, so identical modules attract); post and hole / magnet diameter |

The capacitors count in the checks under the fields:

* a wall that passes over a capacitor gets a notch (capacitor + clearance wide and high), and the check says how much wall is left above it;
* a capacitor that overlaps the LED, or reaches into the next cell, is reported; one taller than the LED shades its cell;
* the joint posts must clear the LEDs and capacitors of the four cells around them; the check gives the largest post that fits;
* the diffuser must be higher than the parts under it, and the LED plus clearance must fit between the walls.

The light on the diffuser is worked out from the LEDs' 120° beam and the free height, plus the sheet's own scattering.
With a grid, the light that hits a white wall comes back evenly over the cell. Under the fields: how much light comes
through, how even a cell is (min / max with every LED alike), and without a grid, how much of an LED's light falls on its
neighbours. In the 3-D view the panel gets its capacitors, walls and joint posts. With a diffuser the frames light the
sheet: one cell per LED with a grid, the full pitch without.

**Module .scad** saves one module as an OpenSCAD file: `grid()` to print, with its notches, posts, holes, tabs, slots and
magnet pockets; `diffuser()` to cut; and `board()` with the LEDs and capacitors, as a see-through reference. All modules
of a set are this one part: modules side by side keep the pitch across the seam, and their half walls make one wall.

The side panel edits the selected **segment**: a run of LEDs with its own effect, palette, speed, intensity, opacity and
three colours. **Split** cuts it in two, **Remove** gives its LEDs to its neighbour; *reverse* runs the effect from the
segment's last LED, *mirror* shows it on the first half and mirrored on the second. Later segments cover earlier ones by
their opacity.

* **Effects** (24): solid, blink, breathe, colour wipe, scanner, hue cycle, palette flow, marquee, twinkle, glitter,
  flames, comet, bouncing dots, confetti, gradient, swell, drift (noise), heartbeat, beacon, and five that use where the
  LEDs are (marked ◫): plasma, rain, radar sweep, ripples, colour wheel. They run along a strip too. Flames burn up each
  column of a matrix. *Speed* 128 is an effect's natural pace. *Intensity* sets size, density or trail length, depending
  on the effect.
* **Palettes** (15): *Effect default*, three made from the segment's colours, and eleven gradients.
* **Power**: the current the chain draws at 5 V is estimated from the colours: *mA per channel* at full brightness, about
  20 mA for a WS2812B, and 1 mA idle per LED. A *Limit* in mA lowers the brightness of the whole chain to stay under it,
  as a power-supply limiter does. The status line shows the current and says when the limit acts.
* **Presets** store the show of the chain under a name (**Save**; the same name replaces it). **Playlists** play presets
  one after another, each for some seconds, once or repeated: name one and press **New**, then **+▶** next to a preset
  adds it to the playlist being edited, and ▶ plays it. Both are kept in `leds/leds.json` of the Lab's data folder (`EMBEDDYN_LOCAL_DATA_DIR`;
  `EMBEDDYN_LEDS_DIR` names another folder), shared by all projects.

While a chain of the schematic is shown with effects, the 3-D view lights that part with the same colours until a run
sends frames of its own. Open the 3-D view in a window of its own (**Windows ▾**) to see both at once.

*The run's frames* reads the `frame` pin of the chain part: wire it to the frame signal of the board's WS2812 / APA102
binding, the same signal that colours the part in the 3-D view. The workspace shows the latest frame of the run on the
chain's layout, with the current it draws. The binding is a `frame` display (`controller: frame`): the chain model is
the `source` of a `Video.DisplayFrame` in the board's platform, which serves its colours as a picture of *n* × 1 dots.

`examples/mechatronics/neopixel-ring-uno.yaml` has all of it. An Arduino Uno in Renode runs a sketch exported from this
workspace (`firmware/neopixel-ring-uno/`: colour wheel, comet and flames, 2 s each, Adafruit NeoPixel on D6).
`Parts.WS2812` decodes the bit stream on PD6, and `renode/neopixel-ring-uno.repl` adds the `DisplayFrame`. The ring in
the 3-D view and *The run's frames* show what the firmware sends:

```yaml
displays:
  - {name: ring, signal: mcu.ring, controller: frame, base: 0xF0000000, period: 0.04}
```

**Export…** renders the show (or a playlist) at the chosen frame rate and writes it as firmware that plays it:

* an Arduino sketch with Adafruit NeoPixel (WS2812) or Adafruit DotStar (APA102, SK9822, which need a clock pin);
* an Arduino sketch with FastLED;
* a C header with the frame table only.

The colours are stored in flash (`PROGMEM`), R G B per LED in chain order, with brightness and the current limit
applied, so the board shows what the preview showed. An export holds at most 1,200 frames and 256 KiB. On an emulated
Arduino Uno the exported sketch drives Renode's `Parts.WS2812` with byte for byte the frames of the preview, which the
tests check.

The effects run in the browser (`gui/static/ledfx.js`, no DOM; `leds.js` is the workspace). The API is
`GET /api/leds` (presets and playlists), `POST /api/leds/save` with `{presets, playlists}` (checked: unique names,
playlists name existing presets, 0 to 3,600 s per entry), and `POST /api/leds/export` with
`{frames, leds, fps, library, chip, pin, clock_pin, name}` (frames as hex), which returns `{file, text}`.

## Control workspace

Designs a sampled controller for a plant and shows what the loop does. The ideas follow Swedish Embedded's control
library and its DC motor instrument (PID from IMC rules, LQI on a model with an integral state, a predictor-form Kalman
filter, a firmware loop that reads a reference and writes a command); the code is embeddyn's own (`controlkit.py`, plain
numpy).

![The Control workspace: a BLDC motor identified at duty 0.5, an LQI design, step, margins and poles](../images/lab-control.png)

**Plant.** A template (DC motor speed or angle from voltage, mass, spring and damper, first order, first order plus dead
time, second order, double integrator), a transfer function (numerator and denominator in powers of s), a state space
(A, B, C, D; one input, one output), one of the [motors](#motors), or one of your rotary actuators: a DC motor made from
its stall torque, stall current and voltage, with the supply voltage as the command's limit. The motor templates:
the PMSM's speed from its q voltage with id held at 0 (and its q current loop's plant), a DC motor's or an ERM's speed
exactly, the LRA's travel from its voltage, and the ultrasonic motor's speed from its frequency about a working point
above the speed's peak (where it pulls out). A BLDC (six-step, volts in) and an induction motor (V/f, hertz in) are
*identified* from their full models at an operating point that you set below the motor (a duty, or a frequency, and a
load torque): the model runs there steadily, its command is stepped a little, and a second-order model with a zero is
fitted to the speed's mean response, so the commutation and the slip are in it. The report gives the speed there and
the fit's error (a warning above 5 %); far from that point the loop differs. It is made discrete at the sample time Ts by zero-order hold
or Tustin. A dead time becomes whole samples of delay.

**Controller.**

| Kind | What you set | How it is made |
|------|--------------|----------------|
| PID | Kp, Ki, Kd, the derivative filter N, the setpoint weight b; or IMC tuning (aggressive, moderate, conservative) | `u = Kp(b·r − y) + Ki∫(r − y) − Kd·dy/dt`, the derivative on the measurement, filtered with Td/N. IMC fits a first order plus dead time model to the plant's step (28 % / 63 % points) and uses the Rivera–Morari–Skogestad rules |
| LQR | a weight Q for each state, R for the command | discrete Riccati equation (doubling algorithm); a static reference gain makes y = r |
| LQI | Q, a weight for the integral of the error, R | LQR on the model with an integral state: no error left by a constant load |
| Pole placement | the closed loop's poles in the s plane (mapped to z = e^(s·Ts)) | Ackermann's formula |

LQR, LQI and pole placement measure only the output: a steady-state Kalman filter (process and measurement noise
variances) estimates the other states. Every controller is one discrete state space from [reference, measurement] to the
command; the states that integrate hold while the command is at a limit (anti-windup).

**What it shows.** The closed loop's step response and command over time, with a reference step, a load step on the
plant's input, measurement noise and the command's limits. The plant runs continuously between samples. It also shows
the open loop, broken at the plant input, as gain and phase over frequency with the phase and gain margins, and the
plant's and the closed loop's poles in the z plane. The tooltips give each pole's ωn and ζ. The report lists rise and
settling time, overshoot, the error left, the largest command, how long it was at a limit, the gains, the discrete
matrices and the checks: an unstable loop, a plant that is not controllable or observable, and a sample time that is
too slow for the plant.

**Encoder.** The controller can read the output through an encoder (`encoders.py`) instead of exactly:

| Kind | What it gives | Presets |
|------|---------------|---------|
| incremental | quadrature A/B (and index Z) counted x1, x2 or x4; a linear scale in metres | 500 and 2048 lines, a gearmotor's 11-pulse hall encoder behind 1:30, a 20 µm linear scale |
| hall | the three BLDC hall sensors, 6 states an electrical turn | 4 pole pairs |
| absolute | a single-turn word of 12 to 23 bits, a turn counter, a read latency | 12-bit I2C, 14-bit SPI, 23 + 16-bit BiSS/SSI |
| sin/cos | analog sin and cos interpolated by an ADC, with offsets, gain mismatch and phase error | 512 periods |
| resolver | the envelopes through an R/D converter | 1 pole pair |

Any kind can sit behind a gearbox and have eccentricity and noise. A speed loop reads the speed estimate (the encoder
then measures the output's integral), a position loop the measured position. The speed comes from the position once a
sample by one of four methods:

- the difference (M method);
- the time between the last two edges (T method, edges at their exact times, like a capture timer);
- the difference through a low-pass filter;
- a tracking observer (PLL).

The step plot draws what the encoder reports next to the true output. The report gives counts a turn, resolution and
the rms of the reading's error. The checks warn of a speed too coarse at full speed, of edges that alias on the
co-simulation step, and of a reading that lags more than half a sample. The margins and poles include the encoder: its
speed estimate (the difference, its filter or the PLL, as states of the plant; the edge period counted as the
difference) and an absolute encoder's read delay (whole samples). Only the steps of its counts are left to the step
test. **Add to the schematic** puts the encoder part between the plant and the controller.

**Encoders on the schematic.** The *Sensors* have the encoder of any kind and the presets above, as `MotorEncoder`
parts:

- inputs: the true `angle` (rad, m for a scale), or `speed` with `integrate` = 1;
- outputs: the measured `position`, the `speed_estimate` (sampled every `period`), the `count`, and the pins of its
  kind (A, B, Z; U, V, W; sin, cos; the absolute `word` and `turns`).

Wire a motor's or actuator's angle (`angle`, `si_position`, a drivetrain's) to `angle`. The pins' outputs are the levels
at the co-simulation step ends: past one edge a step they alias while the count stays right. For emulated firmware, wire
the `count` to an *encoder A/B(/Z) pins* or *hall U/V/W pins* signal of the [Renode
emulation](#renode-emulations-of-your-own): the adapter then toggles the pins at every edge inside the step (see
`docs/reference/renode.md`, *Quadrature encoders*), so a firmware decoding them in interrupts counts every one. Or give
it the count as a firmware variable. Renode's STM32 timers in this build do not count in encoder mode.

**Saving and using it.** Save writes `controls/<id>.control.yaml` into your folder (Settings → Saving locations → Control
designs, `$EMBEDDYN_CONTROLS_DIR`), a library's `controls/` folder, or none for the examples in
`examples/mechatronics/controls`. A saved design is two schematic parts:

- `control_<id>`: the controller, a `DiscreteController` that samples every Ts and holds its command in between, with
  reference and measured in, command and error out;
- `controlplant_<id>`: the plant as a `StateSpacePlant`, with input and load in and output out. Its dead time is left
  out.

**Add to the schematic** places both with a slider for the reference and wires the loop. Saving again updates the
parts already on the schematic. **Code…** gives the controller in Rust (a module using only `core`, so it works in
`no_std` firmware: `Controller::new()`, then `step(reference, measurement)` every sample, f32), TypeScript (an ES module
class, doubles) or C (a C99 header, floats). All three have no allocation, the limits and the anti-windup, and compute
what the schematic part does. With an encoder, the same file has the encoder's side below it: its position from a
counter (`from_count`, or `from_timer16` undoing a 16-bit timer's wrap), the hall levels (`from_hall`), the absolute word
(`from_word`), sin and cos (`from_sincos`, or `from_sincos_counted` with the squared signals' counter at any speed), the
edge captures for the period method (`edge(time, direction)`), and the speed estimate the step test used, once a sample
(`sample(now)`). The tests run it in the three languages against the encoder model.

## Motors

The *Motors* group of the parts holds one motor of each kind with its own parameters, and presets of common sizes
(made-up typical motors, not a maker's data). `motors.py` has the models; parameters in SI (Ω, H, V·s/rad = N·m/A,
kg·m²), phase currents and voltages as peaks. Every rotary motor gives the shaft's `angle` (rad, for an encoder part),
`speed` (rad/s), `rpm` and `torque`, and takes a `load` torque. `friction` is viscous, `coulomb` dry friction (it holds
the shaft below that torque), `drag` a fan's or propeller's.

| Kind | Model | What drives it (`drive`) | Presets |
|---|---|---|---|
| Brushed DC | armature L, R, back-EMF; gearbox and efficiency; brush drop | `duty` −1..1 of the `supply` (an H-bridge) | 130 size 3 V, 385 size 12 V, 25 mm gearmotor 34:1, 16 mm coreless |
| Synchronous (PMSM) | dq frame: Ld, Lq, magnet flux; reluctance torque with Ld ≠ Lq | `inverter`: three duties `a`, `b`, `c` (firmware's FOC or sine PWM); `dq`: `vd`, `vq`; `foc`: `id_ref`, `iq_ref` with a current loop and the voltage limit (`saturated`) | 400 W servo 310 V, 14-pole gimbal, 48 V 2 kW IPM |
| BLDC | three phases, trapezoidal back-EMF, star point; a floating phase's current dies through the diodes | `six_step`: `duty` and its own halls commutate; `inverter`: duties `a`, `b`, `c` and enables `en_a/b/c`, firmware reads `hall_u/v/w` | 2205 2300 kV drone motor, 42 mm 24 V, 12 V fan |
| Asynchronous (induction) | stator and rotor fluxes in the stator frame, cage rotor | `grid`: on line at the rated voltage and frequency when `on`; `vf`: the `frequency` (Hz) with V/f and boost; `inverter`: duties `a`, `b`, `c` | 0.75 kW 4-pole 400 V, 0.18 kW 2-pole 230 V, 5.5 kW on a V/f inverter |
| Vibration | ERM: a DC motor turning an eccentric mass, force m r ω²; LRA: a mass on a spring at its resonance, moved by a coil | ERM: `duty`; LRA: a `voltage`, or with `sine` an `amplitude` and `frequency` | 10 mm coin ERM, cylinder ERM, 175 Hz coin LRA, 150 Hz X-axis LRA |
| Ultrasonic | travelling-wave piezo: the stator's two modes, softening with the amplitude (the pull-out below the speed's peak, with hysteresis); a straight speed-torque line; held unpowered | `averaged`: `frequency` (higher is slower), `voltage`, `direction`; `cycles`: the two phases resolved cycle by cycle, `frequency`, `voltage`, `phase` (+90° forward, −90° back, 0 standing), a `sine` or `square` `waveform`; `voltages`: the phases' instant voltages `phase_a`, `phase_b` from firmware's bridges | 60 mm 40 kHz, 30 mm 45 kHz |

The vibration motors give the body's acceleration now (`vibration`, g) and its amplitude (`acceleration`). Their coils'
time constants L/R are a few microseconds, below the co-simulation step: the model steps the current exactly (the
exponential towards (v − back-EMF)/R, split around the mechanics), so the inductance costs no small step; the brushed
DC motor does the same. The ultrasonic motor's `averaged` drive settles its wave's envelope to the same softened
resonance curve that `cycles` resolves (they agree within 3 %); `cycles` and `voltages` take steps of 1/25 of a period,
which the part sets itself, so they run about a hundred times slower. Its `current` is the piezo's capacitive current
(rms). The BLDC
commutation table, which `six_step` uses and firmware driving the `inverter` should: hall sector 0 = (U, V, W) 101 drives
A+ B−, then 100 A+ C−, 110 B+ C−, 010 B+ A−, 011 C+ A−, 001 C+ B−.

The pins a motor part shows follow its `drive` (and an LRA's). Its co-simulation step is set from its fastest
electrical time (5 to 20 µs). In the Control workspace, *Plant → From a motor* takes any preset as the plant. The tests
(`tests/mechatronics/test_motors.py`) check each kind against its ratings, the inverter drive against the dq model, the
templates and the identified plants against the motors, the exact coil steps, the ultrasonic drives against each
other, the designer's motors from datasheet values, the python adapter's and the exported FMU's use of a model's own
step, and a fan with an encoder through the orchestrator.

A python plant may bring its own step: `integrate(t, x, h, u) -> x` replaces the RK4 substep, and `step_limit`
(seconds) caps the substep below the part's `max_step`. The python adapter and exported FMUs both use them.

## States workspace

!!! info "The tool itself"
    What the editor can do, its code generators and its use with cortex-debug: [CHSM](../tools/chsm.md).

State machines as a drawing and as a linear statechart (the `externals/chsm` submodule; `CHSM_HOME` names another
checkout). The editor runs in the Lab's own process: it needs no build and starts with the workspace. Drawings are kept
in `~/.local/share/embeddyn/states` (`EMBEDDYN_STATES_HOME`); the examples, the private libraries and the folder the Lab
was started in are in the file dialog too, and so are the open project's folder and the home folder: **Open** and
**Save As** reach drawings there and nowhere else on the computer (`POST /chsm/api/list` refuses other folders).

![The States workspace follows emulated firmware, with the heat map](../images/lab-states.png)

A drawing is one of two kinds of machine in C, chosen in the tab **Code** and saved with it: **Simple**, plain C without
a library, or **CRF-based**, an active object with an event queue on the CRF library of `externals/chsm`.

In the tab **Simulate**, **Keep as a test** saves a run in the drawing: its events and what the machine did at each. The
tests run again after every change, and **Show on the drawing** marks what they did not go through. They test the
simulated machine, not the firmware.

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
* **Create a component:** click **＋ Add component…** in the parts library and choose **Symbol only**. Give the
  symbol a name and add its input and output pins with optional units. Select
  the symbol and use **Edit component…** in the inspector to change it later.
  Custom components and their dashed schematic wires are saved in the project
  as drawing metadata.
* **Menu:** right-click a part, a wire, a group or the empty sheet for what can be done with it: edit, rename,
  duplicate, delete, properties.
* **Group:** select parts (drag a box on the empty sheet, or Shift+click) and press **Group** (Ctrl+G). **Close all** draws
  each group as one box, **Groups** in the toolbar also makes them by block, bus or name.
* **Many alike:** **Repeat…** (Ctrl+D) makes connected copies of the selected parts, for example 123 of one board. An edit of
  one copy is made in all of them, unless the copy is set to keep its edits to itself.
* **Colours:** the legend in the lower left corner names the colour of each kind of box and wire in the drawing. Point at a
  line for its meaning; **Show all** lists the others too, and a click on **Colours** folds it.
* **Arrange:** lays the parts out from sources to sinks, and routes the wires around them.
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
* **Check** (F8) runs the design rule check: connections, boards and collisions, with rules you can change and add
  ([guide](../guides/design-rules.md); `POST /api/drc`). Its findings are on the **DRC** page under the drawing and as marks
  on it. Part of it is the review of the wiring, which also runs before every **Run**:
  * outputs that write the same signal (an error);
  * inputs that read a signal nothing writes (they stay at its initial value);
  * unit mismatches, with the conversion;
  * buses with publishers but no subscribers, or the other way round;
  * event pins on no bus.
* **Pan / zoom / fit:** drag with the middle or right button (or Alt+drag), use the mouse wheel, press **F** or
  click **Fit**.
* **Select:** a click selects one part, wire or group; Shift/Ctrl+click adds or removes. Dragging on the empty sheet
  draws a selection box: left to right takes what is wholly inside, right to left what it touches.
* **Groups** (large drawings): the parts gather in groups that close to one box with their outside pins. *Groups*
  picks how: **auto**, **by block** (the system block a part comes from), **by bus**, **by name**, or **off**.
  **Close all** / **Open all**; **Arrange** lays the drawing out again (each group from sources to sinks, groups in
  rows); **Group** (Ctrl+G) makes a group of the selection and **Ungroup** (Ctrl+Shift+G) takes a hand-made one apart.
  A selected group shows its name, members and outside pins in the inspector. The view (groups, closed boxes, wire
  style) is saved with the project under `metadata.gui.view`.
* **Wires: square / curved:** square wires run in lanes; the wires leaving one pin (or reaching one) share a trunk
  with junction dots.

| Library category | Parts |
|---|---|
| Dev boards | the bench's development boards as one-piece parts (see [Dev boards](../guides/dev-boards.md)) and your own boards |
| My parts | parts made in the component builder |
| Controllers | STM32L476 servo firmware (Renode), Renode MCU (generic), PI controller, servo pulse generator, your [control designs](#control-workspace), your [Renode emulations](#renode-emulations-of-your-own), the state machine part |
| Electrical | DC motor armature, SPICE circuit (ngspice-shared) |
| Mechanical | RC servo, geared drivetrain, MuJoCo model (pins from the MJCF), Webots world, FMU |
| Motors | one motor of each kind and the presets of [Motors](#motors) |
| Actuators | your [actuators](#actuators-of-your-own) (servo, gearmotor, stepper, solenoid, or a motor from its datasheet) |
| Sensors | motor encoders (incremental, hall, absolute, sin/cos) |
| Cryogenics | cryocooler, cold plate, heat link, thermometer, temperature controller, dilution unit, vacuum chamber, helium vessel, superconducting magnet, room air, qubit line, transmon, spin echo: [the simulated parts](../lab/cryo.md#the-simulated-parts) |
| Displays | your [display modules](#display-modules-on-the-schematic) |
| Thermal | winding thermal RC |
| Buses | bus / radio channel, CAN bus (arbitration), CAN restbus |
| Wired boards | CANopen master, axis and sensor nodes; I2C master + TMP102; SPI master + LIS3DH; GPS → NMEA reader (UART); Modbus RTU master and slave (RS-485); Ethernet PLC and remote I/O (Modbus/TCP) |
| Radio boards | CANopen → BLE gateway, BLE → Wi-Fi bridge, open and WPA2 access points, WPA2 station, deauther, BLE beacon / sensor / phone, NFC reader and NTAG213, EM4100 card, UHF Gen2 reader and tags, LoRaWAN node and gateway |
| Sources | function generator (sine, square, triangle, sawtooth, step, ramp, pulse, DC), CSV replay, slider, switch, microphone |
| Instruments | oscilloscope, multimeter, logic analyser, X-Y plotter, gauge, LED, watch table, serial monitor (Renode UART console with a send box), LCD display, speaker |
| 3-D bodies | your own (shapes, parameters, constraints, joints, CAD assemblies: [the 3-D body editor](../lab/builder.md#the-3-d-body-editor)), servo + arm, motor shaft, pendulum, wheeled cart, linear slide, lamp, bar, Arduino part (any part of the [Arduino bench](#arduino-bench), to scale) |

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
  * also an X-Y plotter, gauge, LED, watch table, serial monitor, LCD display and speaker.
* **After a run:** drag the time cursor, or press **⟲ replay**, to scrub or replay the
  recording. Every instrument and the 3-D view follow the cursor. **CSV** downloads the run.
  **Metrics** shows the figures of a run, see [Metrics](#metrics).
* **Runs** (dock tab): every run is kept, see [Run history](#run-history).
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

### Metrics

The dock tab **Metrics** has two tables. In a machine with [subsystems](../lab/builder.md#one-subsystem-alone) both are sorted by
them, and keep to the one that is looked at alone.

- **Signals**: least, greatest, mean, RMS and last value of every signal, also while the simulation runs.
- **Metrics**: what the project asks of every run. **＋** beside a signal, or **＋ Metric**, makes one: statistics, how it reaches a
  target (rise time, overshoot, settling), the sum over the time, or when it crosses a level; each from one time to another
  if you like. They are the `metrics:` section of the project file, worked out when a run ends. A new one is worked out at
  once for the run that is shown, and in **Runs** for both runs, also when these are older than the metric.

A run that was stopped has metrics up to there. One that cannot be worked out says why and leaves the others alone.

### Run history

Every run of the Lab is kept, also one that was stopped or failed. The dock tab **Runs** lists those of the open project;
**runs of every project** shows all.

Click a run to compare it with the reference of its project (★), or with the run before it when there is none; the list at
the top chooses another one. The comparison shows:

- each signal of both runs: how far they are apart at most and when, on average (RMS), and when they first part by more
  than 1 % of the range. The signal that differs most comes first; a click plots both;
- **Where**: in a machine with subsystems, how many signals differ in each, the one furthest apart first. A click looks at that
  subsystem alone: its signals, its metrics, and what was changed in it or for all;
- the metrics side by side;
- what changed in the project, in the files it uses (firmware, netlists and models, by their hash), in the versions, and in
  the sliders and switches.

The second run is read at the sample times of the first, only where both ran. It says so when a control was moved or a
message was sent by hand during a run: such a run cannot be repeated exactly.

A run remembers the subsystems its parts were in. For one that was kept before the Lab did so, those of the open project count.
Runs of other projects are always shown whole.

**Show in the instruments** fills the oscilloscopes, meters and the 3-D view with a kept run. Events, such as serial text
and bus frames, are not kept.

**Load file…** makes a load case of the run, for a study of heat, stress or flow. Pick signals, the statistic of each and the
body it acts on; the totals stand beside them. **Save…** writes a `.json` and a `.csv` and asks before it replaces a file.

**Tube study…** solves in SolidCraft how hot a CT scan makes the X-ray tube's anode. It works in the background and **Stop** ends
it. **Use in the open project** gives the fitted values to every tube of the project; Ctrl+Z takes them back. The
[multiphysics guide](../guides/mechanical-multiphysics.md#loads-from-a-run) explains both.

The last 200 runs stay, up to 1 GB; older ones are removed by themselves. A run with a name or the star stays until you
delete it. They are in `runs` of the Lab's data folder. `EMBEDDYN_RUNS_DIR` names another folder; `off` keeps nothing.
`embeddyn mechatronics run` on the command line has a store of its own (`.embeddyn/runs`), which this tab does not show.

## Monitor

The Monitor (Alt+2) plots what a session sends: a line such as `Embeddyn:temperature=21.5` that the firmware prints, or points
that a program posts to `/api/studio/sessions/<id>/telemetry`. Every point is stored, so all of the record can be looked at
later, also of a session that has ended. When no session is chosen, the one that runs is opened.

**Channels** come by themselves into the list on the left, with their newest value. Tick what you want to see; a
double-click shows only that one. Text values are listed but not drawn. **a lane each** gives every channel a strip and a
scale of its own.

**Moving about.** The plot follows the newest point. **Hold** stops it; the recording goes on, and **Live** follows again.

| On the plot | |
|---|---|
| drag | look closer |
| wheel | zoom about the pointer |
| Alt+drag, or the middle button | move |
| double-click, `F` | the whole record |
| click, Shift+click | cursor A, cursor B; drag a cursor to move it, `Esc` removes both |
| `Space`, arrow keys | hold or live, move |
| right click | the same as a menu, and **Trigger on … at …** for the curve and level under the pointer |

**Measurements** stand below the plot: smallest, largest, peak to peak, mean, RMS, number of points and points a second, of
the part shown or, with two cursors, between them. They use every stored point, also when the picture is thinned (a long
record is drawn with the smallest and the largest value of every piece). Each point counts the same: with unevenly spaced
points, the mean is not the mean over time. The value at a cursor is that of the last point before it.

**Trigger** shows the signal around the moment when a channel crosses a level: **each time**, or **once, then hold**
(**Live** arms it again). **Before** sets how much of the window lies before the trigger. With noise, set **Hysteresis**: the
signal must go that far beyond the level before the next trigger counts. After a trigger, the next one can come one window
later. **Triggers** lists the last 200, found in the whole record; a click shows one. For an analog signal the time lies on
the line between the two points; for a logic signal it is that of the point that changed.

**Firmware variables** reads variables by name while the firmware runs, and writes them. No line has to be printed for it. Type
a part of a name and choose one: `speed`, a member (`pid.kp`), an element (`table[2]`), a static variable of a function
(`main.count`). It becomes a channel like the others, so cursors, trigger and CSV work with it.

* **The names** come from the ELF file of the session, or from the one chosen under **Names from**; build it with `-g`. Without
  debug information only names and sizes are known. The Lab compares some of the code in memory with the file and says so
  when it is another program: the variables of another build lie elsewhere.
* **Writing:** type a value (also `0x1F`, `true`, or the name of an enum value) and press Enter. The value shown afterwards has
  been read back; the firmware may already have changed it. A bit field is written with the bits beside it: if the
  firmware changes one of those in the same moment, that change is lost. Constants are not written.
* **Readings per second** is what you ask for, up to 1000; the line below shows what is really reached and the longest gap. A
  signal that changes faster than half the real rate looks slower than it is, or like another signal. At most 32 variables and
  10 000 points a second; every point is stored.
* **Renode:** works with every session that runs, also with a script (`.resc`). With the first variable the Lab makes an External
  Control server in the emulation. It listens on a free port, on all network interfaces, only until the Lab has connected.
  With several machines, choose one. The points carry the time of this computer, as printed lines do; the line below the
  names shows how fast the simulation runs against it. While the emulation is paused there are no new points.
* **A real chip:** through the Tcl port of OpenOCD, either of a session of the Emulation workspace or, with **Attach to OpenOCD…**, of
  one that already runs (OpenOCD Studio in the Debug probe workspace uses port 6666). The chip must allow its memory to be
  read while it runs: Cortex-M does, others may have to be halted. Several variables are read one after the other, not in the same instant.
* Not for C2000 and AVR, whose data addresses are not those of the bus, nor for programs of this computer.

The same over HTTP, below `/api/studio/sessions/<id>`: `GET variables?query=`, `POST watch` with `{"variables": ["speed"], "rate": 100}`,
`GET watch`, `POST watch/write` with `{"variable": "pid.kp", "value": 2.5}`.

**Filter the points before they are drawn** has an expression and a pipeline of filters. The measurements then use the filtered
points, the newest 100 000 of the part shown; the trigger always uses the unfiltered signal.

**CSV** saves every point of the part shown as `time,channel,value`; **PNG** saves the picture.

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

The **Breadboard** tab draws the project's ngspice circuit the way it would sit on a solderless breadboard, in the
manner of Fritzing. When the schematic holds more than circuits, it opens the **whole project on the bench**: the
circuit on the breadboard, and every other part (boards, models, sources, instruments, buses) as a module beside it,
one terminal for each wired pin, the schematic's wires as jumpers (`gui/bench.py`; the layout is kept as
`<project>.bench.yaml`). Its toolbar has **3-D** (the bench as a model that runs), **▶ Run**, **Meter**, **Scope**,
**Names** and **Dark**; the [breadboard guide](../guides/breadboard.md) walks through a live run.

The parts are drawn as such:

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

## Circuit view

The **Circuit** tab draws the same circuit as a schematic with standard symbols (IEC or ANSI). Add parts with **＋ Part**, drag
from pin to pin to wire them, let go on the empty sheet for ground, a supply or a named net. **▶ Run** simulates while you
draw and shows voltages and the direction of the currents; **Analyze** opens the
[analyses](../guides/circuit-analysis.md). The list on the left also opens netlists and LTspice drawings (`.asc`).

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

**Markings** (beside Parts and Nets) shows a picture of every part that can carry a marking, cut from the original photo or
from the close-up that matches, parts with many pins first. Type what you read, `/` between the lines, and press Enter for
the next one. ↻ turns a picture by a quarter; with the text upright, pin 1 is known too. The pictures are in `markings/` of the
scan folder (`POST /api/scan/crops`).

Photos dropped here are checked at once, before the scan of several minutes: pixels, focus (how much detail the
picture really holds) and glare. The log says what is wrong; the scan can be started all the same.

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

A **system file** (a project with a `system:` key: blocks with `use`, `contains`, `repeat` and `connect`, see
[System workbench](../SYSTEM_WORKBENCH.md)) is flattened when it opens: its blocks become parts with global names,
grouped by block on the schematic, and the inspector shows its tree. **Save** refuses to overwrite a system file with
the flat project (it would lose the blocks); use **Save as** for a flat copy.

The Lab writes these files besides project files: `<project>.breadboard.yaml` and `<project>.bench.yaml` (layouts),
`lab-settings.yaml`, `leds.json`, `*.actuator.yaml`, `*.emulation.yaml`, `*.control.yaml`, display modules, boards and
LVGL screen folders, each in its folder of [Lab settings](#settings).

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
| `gui/bench.py` | the whole project on the bench (breadboard modules, `.bench.yaml`) |
| `gui/control.py` | the Control workspace's API; the designs as parts (`controlkit.py` does the maths, `encodercode.py` the encoder code) |
| `gui/leds.py` | the LEDs workspace: effects, layouts, sketches |
| `gui/labsettings.py` | Lab settings (`lab-settings.yaml`) |
| `gui/actuatormods.py`, `gui/displaymods.py`, `gui/emulationmods.py` | the actuator, display-module and emulation designers' API (their files: `boardkit/actuators.py`, `displays.py`, `emulations.py`) |
| `gui/lvglscreens.py` | screens of displays: the designer in display mode, LVGL code (`lvglkit/`) |
| `gui/harness.py`, `gui/hdl.py`, `gui/pins.py`, `gui/mechanical.py`, `gui/uidesign.py` | the Harness, HDL, Pins, Mechanical and UI workspaces: their tools as child processes |
| `gui/livecircuit.py`, `gui/sound.py`, `gui/wokwi.py`, `gui/boards.py`, `gui/tools.py` | the live breadboard circuit, the speaker and microphone, Wokwi import and export, own boards, `/api/v1/tools` |
| `gui/static/` | `studio.js` (workspaces, activity and status bars, Studio pages), `builder.js` (component builder), `studio.css`; `app.js` (Design shell), `schematic.js` (SVG editor) with `clusters.js` (groups), `panels.js` (resizable panels), `breadboard.js` (breadboard view) with `livebench.js` and `breadboard3d.js`, `scan.js` (scan view), `ops.js` (edit operations), `store.js`, `inspector.js`, `instruments.js`, `analyzer.js` (protocol analyzer) with `bytediff.js` (changes view), `scene3d.js`, `render3d.js`, `gl3d.js`, `parts3d.js`, `board3d.js`, `exact3d.js` (3-D); the workspaces' `control.js`, `leds.js` (`ledfx.js`, `ledmech.js`), `states.js`, `harness.js`, `hdl.js`, `pins.js`, `programmers.js`, `labsettings.js`; the designers' `actuatorbuilder.js`, `displaybuilder.js`, `emulationbuilder.js`, `boardbuilder.js` and `boardpanel.js`, `components.js`, `libraries.js`, `boarddocs.js`, `sound.js` |

Two core changes support the Lab:

* `CoSimulationOrchestrator.iterate()` yields one row per macro step, and `run()` now uses it.
* `MechatronicProject.from_mapping()` builds a project from a parsed document.

**Security:** the API opens and writes project files and launches simulators, so the server binds to 127.0.0.1 by
default and refuses cross-origin POSTs and DELETEs. It writes project files and the files listed under [Files](#files),
each in its own folder. Another `--host` needs `--allow-remote` and an access token (`--token`, `EMBEDDYN_LAB_TOKEN`
or `--token-file`; one is generated otherwise): every request then carries it as `Authorization: Bearer`, or the
cookie that opening `/?token=...` once sets. See the [deployment guide](../DEPLOYMENT_LOCAL.md).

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

The newer parts have tests of their own:

* `test_controlkit.py`: the Control workspace's plants, controllers, discretization, margins, the encoder in the loop
  and the generated code compiled and run in C, Rust and TypeScript;
* `test_motors.py`: every motor kind against its ratings, the templates and identified plants against the models,
  the coil and ultrasonic drives, the actuator designer's motors, the adapter and FMU step hooks;
* `test_encoders.py`: encoder models, the Renode quadrature input, the decoder code against the model;
* `test_actuators.py`, `test_displays.py`, `test_emulations.py`: the designers, their files, parts and boards;
* `test_labsettings.py`, `test_lvglkit.py`, `test_bench.py`: Lab settings, LVGL screens, the whole-project bench;
* `test_system.py`: system files, flattening and the Save refusal.

`tests/mechatronics/test_partsbom.py` covers real connectors and the BOM (the Harness workspace):

* board connectors from `board.yaml`, their pins mapped to the board's schematic ports;
* the project's BOM lines: PCB, microcontroller with its maker, part chips, connectors, links back; simulation nodes left out;
* plugs in the harness netlist: the chosen housing and contact, the ports moved onto the plug, wire part and length;
* with the real RouteCore: catalogue search and mates through the Lab, the Connectors plan (mates, contacts, wires
  the contact takes), the harness with plugs, the merged BOM (contacts per wired pin, wire in metres) and its CSV.

RouteCore's own `tests/parts-bom.test.mjs` checks the catalogue (every connector mates with a part that exists, every
crimp housing has its contact), the store's search, BOM origins and CSV, and the harness BOM over HTTP.

`tests/mechatronics/test_leds.py` covers the LEDs workspace:

* every effect on a strip, a ring and a matrix, repeatable and moving;
* the layouts of all chain parts of the catalog;
* matrix wiring: cells, the data-out corner, the corners a data-in corner can reach, parts rebuilt from settings, and the settings saved with the project;
* panels chained into a large matrix: panel order, a panel wired otherwise, `panel_wiring` text, a part of 3 × 2 panels;
* module mechanics: capacitor notches, overlap and shadow checks, joint posts that must clear LEDs and capacitors, mated joints across seams, diffuser light (spot, evenness, crosstalk, grid), the 3-D parts and the `.scad` export;
* segments, mirror, reverse, brightness, the current limit and playlists;
* presets and playlists saved and checked;
* sketches and headers for each library and chip;
* the HTTP API and the workspace in the page;
* the `neopixel-ring-uno` example: its sketch is an export of the workspace;
* with `RENODE_BIN` and arduino-cli: an exported sketch on an emulated Uno shows the preview's frames;
* with `RENODE_BIN`: a run of the example sends frames of its sketch to the ring.

`tests/mechatronics/test_breadboard.py` covers the breadboard view:

* netlist parsing: models, continuations, subcircuits, `.control`;
* an automatic layout of every example netlist that matches it, with one lead per hole;
* opens, shorts and unplaced legs;
* export with changed, removed and added parts;
* sidecar files and the breadboard API;
* an ngspice run of `ir-curtain-channel.yaml`.
