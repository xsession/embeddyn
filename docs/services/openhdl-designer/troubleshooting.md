# Troubleshooting

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openhdl-designer/docs/troubleshooting.md. Do not edit here. -->
!!! info "This page belongs to OpenHDL Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/troubleshooting.md`](https://github.com/xsession/openhdl-designer/blob/6a11af9067034326b89974d7e1a977947f538850/docs/troubleshooting.md). To change it, change it there.


The messages below are the ones the program shows. Each has its cause and what to do. Look first at two places:

- the tab **Transcript** of the messages pane (Ctrl+J), which shows what the designer and the tools did;
- **Build**, tab **Toolchain**, which shows the tools the server found.

## Starting

| What you see | Cause | What to do |
| --- | --- | --- |
| The menu bar says **no local service** | The page cannot reach the API. | Start the server (`pnpm start` or `pnpm dev`) and reload the page. In development mode the API must run on port 4310. |
| `Save failed: …`, `The project list is not available: …` | The same: these actions need the server. | Start the server. Until then, **File > Download project file** saves your work through the browser. |
| The address of the server answers "not found" instead of showing the workbench | The built user interface is missing, so the server offers the API only. | Run `pnpm build`, or set `OPENHDL_WEB` to the folder of the built user interface. |
| `pnpm: command not found` | corepack is not switched on. | Run `corepack enable`. |
| `OSS CAD Suite not found at …` from `scripts/openhdl-env.sh` | The suite is not installed where the script looks. | Run `pnpm toolchain:install`, or set `OSS_CAD_SUITE_ROOT` to the folder of the suite. |
| The server stops at start with an "address in use" error | Another program uses the port. | Set `OPENHDL_PORT` to a free port. |
| **File > Open…** says **No saved projects in the data folder yet.** | Nothing was saved, or the server uses another data folder than you think. | Save a project. The data folder is `OPENHDL_DATA`; without it, it is `data` in the folder the server was started in. |
| `unsafe path` | A project path or output folder points outside the data folder. | Use a path inside the data folder. |

## Pins

| What you see | Cause | What to do |
| --- | --- | --- |
| **Pins are set in pin_configurator**, with a list of folders | The server did not find the FPGA pins page of pin_configurator. | Put a checkout of `pin_configurator` beside the folder of OpenHDL Designer, or set `OPENHDL_PIN_CONFIGURATOR` to its folder. Then start the server again. |

## Lint and simulation

| What you see | Cause | What to do |
| --- | --- | --- |
| `Lint: verilator did not run: …` (or `ghdl`) | The tool is not installed or not found. | Install the OSS CAD Suite and check **Build > Toolchain**. To stop lint after each save, switch the **on save** button in the messages pane off. |
| `VHDL is checked for syntax only.` | A note, not an error: lint does less for VHDL. | Nothing. |
| `The project has no top module` | The project has no components, or no top unit. | Open a component and choose **Edit > Make the open component the top**. |
| `The generated testbench is SystemVerilog; designs with VHDL units cannot be simulated here yet.` | The design has a component in VHDL. | Set the language of the components to SystemVerilog or Verilog. |
| `Simulation failed at compile` | The simulator did not start, or the generated sources have an error. | Read the tab **Transcript** of the **Simulation** workspace. Check **Build > Toolchain** for `iverilog`, `vvp` or `verilator`. |
| `Simulation finished: … (dump truncated)` | The wave file was too large to send whole. | Make **Run ns** smaller. |
| **No signals in the wave window. Add them from Objects.** | The run is done, but no signal is shown. | Double-click signals in **Objects**. |

## Compilation

| What you see | Cause | What to do |
| --- | --- | --- |
| `Compilation failed in Synthesis` (or another task) | A tool ended with an error. | Read the tab **Messages** of the **Build** workspace. |
| `Choose a device part and package to place and route.` | The project has no device, so the flow stops after synthesis. | Choose the device in **Pins**. |
| `No open place and route tool is driven for <family>; use the exported constraints in the vendor tool.` | Only iCE40, ECP5, Artix-7 and Spartan-7 are placed and routed. | Use **File > Export for a vendor's tool…** and finish in the vendor's tool. |
| `Artix-7 and Spartan-7 images need the openXC7 package: set OPENXC7 to its folder.` | `OPENXC7` is not set. | Set `OPENXC7` and `XRAY_DB`, and start the server again. |
| `Every pin needs a pad for this family; without one: …` | Ports of the top unit have no pin (Artix-7, Spartan-7). | Give every named port a location in **Pins**. |
| `VHDL units need the GHDL plugin for Yosys, which this flow does not drive yet.` | The design has a component in VHDL. | Use SystemVerilog or Verilog for synthesis. |
| **The local service did not answer.** in the tab **Toolchain** | The server is not running. | Start it. |

## Debug

| What you see | Cause | What to do |
| --- | --- | --- |
| **Icarus Verilog was not found: the emulator cannot start.** | The emulator runs on Icarus Verilog. | Install the OSS CAD Suite, or put `iverilog` and `vvp` on the path. |
| `The image model is not available (…); running the synthesised netlist instead.` | The built image cannot be decoded for this device or setup. The session still runs. | Nothing, or see the next two lines. |
| `ECP5 images need the fpga_emulator checkout: set FPGA_EMULATOR_HOME to its FPGA-Emulation-Pilot folder` (the same for Artix-7 and Spartan-7) | The image reader for these families is a separate project. | Set `FPGA_EMULATOR_HOME`, and `OPENHDL_PYTHON` to a Python 3.12 or newer. |
| `The netlist model is not available (…); running the generated HDL instead.` | Synthesis did not give a netlist. The session still runs. | Read the **Launch log**. |
| `No clock is known: add a clock constraint in Pins, or drive the clock pin by hand.` | The emulator does not know which input is the clock. | Add a clock in **Pins**. |
| `No such debug session: start one again` | The session ended, or the server was started again. | Press **Launch**. |
| **No programming cable that openFPGALoader knows.** | No cable was found. | Plug the cable in and press **Scan**. In Docker, pass the USB device into the container. |
| `Choose a cable or a board for openFPGALoader.` | The hardware target has neither. | Fill in **Cable** or **Board**. |
| `The build made no image for this device, so there is nothing to load.` | There is no open place and route for the device. | Use the emulator, or the vendor's tool. |
| `The probe needs a clock constraint.` / **Needs a clock constraint in Pins.** | The probe must know the frequency of the clock for its serial link. | Add a clock in **Pins**. |
| `Choose the serial port of the probe to watch and force pins.` | The probe is on, but no port is chosen. | Choose the **Probe serial port**; **Scan** lists the ports. |
| `Probe: …. Check the serial port, the pins of dbg_rx and dbg_tx, and the baud rate.` | The probe did not answer. | Check the three things the message names. |
| `The probe answered with another layout (…): is this image in the device?` | The device holds an older image. | Launch again, so that the device is loaded with the present design. |
| **Pin values are unknown without the probe.** | The device runs without the probe. | Tick **Add the debug probe to the design** and launch again. |
| `Could not set up <port>: …` | The serial port could not be opened. The link uses `stty`, so it works on Linux and macOS only. | Check the rights on the port. |

## Import

| What you see | Cause | What to do |
| --- | --- | --- |
| **No project file (.xpr, .xise, .qsf, .ldf, .rdf or a project script) is among these files.** | The chosen folder has no vendor project. | Choose the folder that holds the project file and the sources. |
| `The import contains more than 10,000 files. …` or `The import exceeds the 100 MiB virtual-file limit.` | The folder is too large. | Choose a smaller folder, without build results. |
| `Import path is outside OPENHDL_IMPORT_ROOTS: …` | `POST /api/hdl/import-directory` was asked for a folder the server may not read. | Add the folder to `OPENHDL_IMPORT_ROOTS`. |
| `Command is not allowed: …` | A toolchain entry of the project names a command that is not in `OPENHDL_ALLOWED_TOOLS`. | Add the command to the list, if you trust it. |
| `Unknown toolchain …` | The project has no toolchain entry of that name. | Check the name under `toolchains` in the project file. |

## Still stuck?

Read the limits in the [feature matrix](feature-matrix.md): some things are not supported yet. The work folder
of the last run is `.work/<project>` in the data folder; the commands and their output are there and in the
transcripts.
