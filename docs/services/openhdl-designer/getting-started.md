# Getting started

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openhdl-designer/docs/getting-started.md. Do not edit here. -->
!!! info "This page belongs to OpenHDL Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/getting-started.md`](https://github.com/xsession/openhdl-designer/blob/6a11af9067034326b89974d7e1a977947f538850/docs/getting-started.md). To change it, change it there.


This page takes you from a fresh checkout to a simulated and compiled design. It uses the demonstration project
that ships with OpenHDL Designer, so you need no files of your own.

## What OpenHDL Designer is

OpenHDL Designer is an offline FPGA design workbench that runs in the browser. You draw a design as components
and connections, and it generates the HDL, the register banks and the constraint files. It then simulates,
synthesises, places and routes the design with open tools, and runs it on an emulator or on a real FPGA. It is
for FPGA and embedded engineers, students and teachers who want one graphical tool on top of the open FPGA tools.

What you can do with it:

- Keep a library of components with ports, parameters, bus interfaces and register maps.
- Draw a hierarchical block design; a bus connects with one line.
- Draw state machines and fill in truth tables.
- Generate SystemVerilog, Verilog or VHDL, register banks, C headers and register pages.
- Assign FPGA pins and clocks, and read or write the pin files of the vendors' tools.
- Simulate with Icarus Verilog or Verilator and look at the waves.
- Compile with Yosys and nextpnr to a bitstream (iCE40, ECP5, Artix-7, Spartan-7).
- Debug on an emulator or on the device, with live pins.
- Import and export projects of Vivado, ISE, Quartus Prime, Diamond and Radiant, and IP-XACT documents.

The full list, with the limits, is in the [feature matrix](feature-matrix.md).

## What you need

| Need | For what | Notes |
| --- | --- | --- |
| Node.js | The server and the build | The Docker image uses Node 22. The server framework (Fastify 5) needs Node 20 or newer. |
| pnpm 9 through corepack | Installing and building | `corepack enable` gives you the pinned version (`pnpm@9.15.4`). |
| OSS CAD Suite | Simulation, compilation, debugging | Optional for drawing and generating. See [OSS CAD Suite](oss-cad-suite.md). |
| Docker | Only for the container way | It brings the OSS CAD Suite with it. |

!!! note
    Drawing, checking and generating HDL work in the browser alone. Saving, simulation, compilation and debugging
    need the local service.

## Install and start

There are three ways. Choose one.

### 1. One process (the usual way)

Run these commands in the folder of OpenHDL Designer:

```bash
corepack enable
pnpm install
pnpm build
OPENHDL_HOST=127.0.0.1 OPENHDL_PORT=4310 pnpm start
```

Then open `http://localhost:4310`. One process serves the user interface and the API.

`OPENHDL_HOST=127.0.0.1` keeps the service on your own computer. Without it the service listens on all network
interfaces.

### 2. Development mode

```bash
corepack enable
pnpm install
pnpm build
pnpm dev
```

Then open `http://localhost:4300`. The user interface runs on port 4300 and reloads when you change the source.
The API runs on port 4310.

### 3. Docker

```bash
docker compose up --build
```

Then open `http://localhost:4300`. The projects are kept in the folder `data` beside the Compose file. The image
contains a pinned OSS CAD Suite, so simulation and compilation work at once.

### Add the tools (ways 1 and 2)

Simulation and compilation need the tools of the OSS CAD Suite. The server finds them in this order:

1. the folder named by `OSS_CAD_SUITE_ROOT`,
2. `/opt/oss-cad-suite`, then `tools/oss-cad-suite` and `.tools/oss-cad-suite` in the folder the server was started in,
3. the system path.

This command downloads the suite into `tools/oss-cad-suite`. The second line sets `OSS_CAD_SUITE_ROOT` for
this shell, so the server finds the suite in every way of starting it:

```bash
OSS_CAD_SUITE_VERSION=2026-07-15 pnpm toolchain:install
source scripts/openhdl-env.sh
```

Start the server from the same shell afterwards. On Windows, see [OSS CAD Suite](oss-cad-suite.md).

To check what the running server found:

```bash
pnpm toolchain:status
```

The same list is in the workbench: **Build**, tab **Toolchain**.

## First steps: the demonstration project

A new browser session opens the demonstration project `demo-soc`. It is a small system for an iCE40 HX8K: an APB
master that writes registers at start-up (`apb_boot`, a state machine), a timer with a register map (`timer`) and
an LED counter (`led_counter`). The same project is the file `examples/demo-soc/project.ohdl.json`.

If you see another project, choose **File > Open demonstration project**.

### Step 1: look at the screen

1. Look at the right end of the menu bar. It says **local service** when the server answers.
2. Look at the rail at the left. It has ten workspaces, from **Project** to **Debug**.
3. Look at the **Project navigator** beside it. The tab **Hierarchy** shows `demo_soc` and the three components in it.

You should see the workspace **Design** with the block diagram of `demo_soc`: three blocks named `u_boot`,
`u_timer` and `u_leds`, and the wires between them.

!!! note
    If the menu bar says **no local service**, you can still draw and generate. Saving, simulation, compilation
    and debugging will not work. See [Troubleshooting](troubleshooting.md).

### Step 2: open a component

1. In the navigator, click `timer`.
2. Click **Component** in the rail.
3. Click the section **Memory maps**.

You should see the registers of the timer and their bit fields. The other sections are **General**,
**Parameters**, **Ports**, **Bus interfaces**, **Address spaces**, **Implementation** and **File sets**.

### Step 3: look at a state machine

1. In the navigator, click `apb_boot`.
2. Click **Design** in the rail, then the tab **State machine**.

You should see the states as boxes with their `entry/`, `do/` and `exit/` statements, and transitions with
`[condition]/ action` labels. The same machine is beside it as an outline. Drag a state to move it.
**Ctrl+Z** takes a change back.

### Step 4: check the design

1. Choose **Processing > Check design integrity**.

The messages pane opens at the bottom and the transcript gets a line with the number of errors, warnings and
notes. When nothing is wrong, the pane says **No problems: the design passes every integrity check.** The
checks also run while you edit.

### Step 5: generate the HDL

1. Click **Generate** in the toolbar. The workspace **HDL** opens.
2. Click a file in the list **Generated files**.

You should see the generated source. Besides one HDL file for each component there are:

| Folder | Content |
| --- | --- |
| `regs/` | The register bank of each memory map |
| `include/` | A C header with the register addresses |
| `doc/` | A register page in Markdown |
| `constraints/` | The pin file for the chosen device (a `.pcf` for the iCE40 of the demonstration) |

Nothing is written to disk yet. **Download file** saves the shown file through the browser.

### Step 6: save the project and write the files

1. Press **Ctrl+S**.
2. Choose **File > Write generated files**.

After step 1 the message is `Saved demo-soc/project.ohdl.json`. After step 2 the message names the folder and
the number of files. The files are in the data folder of the server, under `demo-soc/generated`.

!!! note "Where is the data folder?"
    It is the folder named by `OPENHDL_DATA`. Without that setting it is `data` in the folder the server was
    started in: the root of the repository for `pnpm start`, and `apps/server` for `pnpm dev`.

### Step 7: simulate

1. Click **Simulate** in the toolbar. The workspace **Simulation** opens.
2. Leave the setup as it is: simulator **Icarus Verilog**, clock `clk`, period 10 ns, reset `rst_n`, run 1200 ns.
3. Click **Compile and run**.
4. In the pane **Objects**, double-click a signal to add it to the wave window. Add `led`, for example.

You should see the chip **finished** in the toolbar, the design hierarchy under **Structure**, and the signal in
the wave window. The tab **Transcript** shows what the tools printed. The tab **Testbench** shows the generated
testbench, and **Stimulus** is where you add timed values for the inputs.

### Step 8: compile

1. Click **Compile** in the toolbar. The workspace **Build** opens.
2. Click **Start compilation**.

The tasks run from top to bottom: analysis and elaboration, synthesis, place and route, assembler. At the end
the tab **Flow summary** says **Compilation was successful** and names the programming file. Look at
**Resource usage** for the cell counts and at **Netlist viewer** for the elaborated design.

### Step 9: run it on the emulator

1. Leave the switch in the toolbar on **Emulator**.
2. Press **F5**, or click **Debug**. The workspace **Debug** opens and the design is built and started.
3. In the tab **Pins**, watch the outputs while the time advances. **Pause** stops it.
4. Click the tab **Waves**, then **Read waves**, to see what the emulator recorded.

The tab **Launch log** says which model runs: the built image, the synthesised netlist or the generated HDL.
**Stop** ends the session.

## Open one of the other examples

**File > Open…** lists the projects in the data folder of the server. To see an example there, copy its folder
into the data folder. For a server started with `pnpm start`:

```bash
mkdir -p data
cp -r examples/counter data/
```

Then choose **File > Open…** and click the project.

| Example | What it shows |
| --- | --- |
| `examples/demo-soc` | The demonstration project: APB master, timer with registers, LED counter, iCE40 HX8K |
| `examples/counter` | One component with a state machine |
| `examples/spartan6-spi-bridge` | An SPI slave for an XC6SLX9, for the **SPI** tab of a debug session |
| `examples/artix7-spi-bridge` | The same design for an XC7A100T, built with nextpnr-xilinx |

## Where to go next

- [User guide](user-guide.md): every workspace, menu and key.
- [Reference](reference.md): settings, file formats, generated files and the HTTP API.
- [Troubleshooting](troubleshooting.md): messages and what to do about them.

## Licence

MIT. See the file `LICENSE` in the root of the repository.
