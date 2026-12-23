# Reference

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openhdl-designer/docs/reference.md. Do not edit here. -->
!!! info "This page belongs to OpenHDL Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/reference.md`](https://github.com/xsession/openhdl-designer/blob/6a11af9067034326b89974d7e1a977947f538850/docs/reference.md). To change it, change it there.


Settings, commands, file formats, generated files and the HTTP API of OpenHDL Designer. For the screen, see the
[user guide](user-guide.md).

## Commands

Run these in the root folder of the repository. They are the scripts of `package.json`.

| Command | What it does |
| --- | --- |
| `pnpm install` | Installs the dependencies of all packages |
| `pnpm build` | Builds the packages, the server and the user interface |
| `pnpm start` | Starts the built server: API and user interface on one port (4310) |
| `pnpm dev` | Starts the server (4310) and the user interface (4300) for development |
| `pnpm test` | Runs the tests (Vitest) |
| `pnpm lint` | Runs the lint script of every package |
| `pnpm docker:up` | The same as `docker compose up --build` |
| `pnpm toolchain:install` | Downloads the OSS CAD Suite into `tools/oss-cad-suite` |
| `pnpm toolchain:status` | Asks the running server which tools it found |
| `pnpm vscode:build`, `pnpm vscode:test`, `pnpm vscode:package` | Build, test and package the VS Code extension |
| `pnpm vscode:package:offline` | Packages the extension without access to a registry |

## Ports and addresses

| Way of starting | User interface | API |
| --- | --- | --- |
| `pnpm start` | `http://localhost:4310` | `http://localhost:4310/api` |
| `pnpm dev` | `http://localhost:4300` | `http://localhost:4310/api` (the user interface passes `/api` on) |
| `docker compose up` | `http://localhost:4300` | `http://localhost:4300/api` |

## Settings (environment variables)

The server reads these when it starts.

| Variable | Default | Meaning |
| --- | --- | --- |
| `OPENHDL_HOST` | `0.0.0.0` (all interfaces) | The address to listen on. Use `127.0.0.1` on a desktop. |
| `OPENHDL_PORT` | `4310` | The port. `PORT` is read when `OPENHDL_PORT` is not set. |
| `OPENHDL_DATA` | `data` in the folder the server is started in | The data folder: projects, generated files and the work folder `.work`. |
| `OPENHDL_WEB` | `apps/web/dist` | The built user interface. When the folder is missing, the server offers the API only. |
| `OSS_CAD_SUITE_ROOT` | `/opt/oss-cad-suite`, `tools/oss-cad-suite` or `.tools/oss-cad-suite` when one exists; else the system path | The folder of the OSS CAD Suite. |
| `OPENHDL_ALLOWED_TOOLS` | The tools of the OSS CAD Suite, `nvc` and `nextpnr-xilinx` | Comma-separated names of the commands that a project's own toolchain entries may run. |
| `OPENHDL_IMPORT_ROOTS` | None (the data folder only) | More folders from which `POST /api/hdl/import-directory` may read. Separate them as in `PATH`. |
| `OPENHDL_PIN_CONFIGURATOR` | A folder `pin_configurator` beside OpenHDL Designer | The folder of pin_configurator, for the **Pins** workspace. |
| `OPENXC7` | None | The unpacked openXC7 package (nextpnr-xilinx), for Artix-7 and Spartan-7 bitstreams. |
| `XRAY_DB` | None | The Project X-Ray database, for the same. |
| `FPGA_EMULATOR_HOME` | None | The `FPGA-Emulation-Pilot` folder of fpga_emulator, for the image model of ECP5, Artix-7 and Spartan-7 in the emulator. |
| `OPENHDL_PYTHON` | None | A Python 3.12 or newer, for fpga_emulator. |
| `OPENHDL_BODY_LIMIT` | `104857600` (100 MiB) | The largest request body, in bytes. |
| `OPENHDL_LOG` | On | Set it to `0` to switch the request log off. |

For development, `OPENHDL_API_PORT` tells the user interface of `pnpm dev` which API port to pass `/api` on to
(default `4310`).

The toolchain installer reads `OSS_CAD_SUITE_VERSION` (a date such as `2026-07-15`, or `latest`),
`OSS_CAD_SUITE_DEST` (default `tools` in the current folder) and `OSS_CAD_SUITE_ARCH`.

## The data folder

```text
<data folder>/
  <project name>/
    project.ohdl.json        the saved project
    generated/               written by "Write generated files" (the Output directory setting)
  .work/                     work folders of simulation, compilation and debug sessions
```

Every path a request names is resolved inside the data folder. A path that leaves it is refused.

## The project file

A project is one JSON file with the ending `.ohdl.json`. The graphical model in it is the source of truth; the
HDL is generated from it. Files of schema version 1 are brought to version 2 when they are opened.

| Field | Content |
| --- | --- |
| `schemaVersion` | `2` |
| `name` | The name of the project |
| `top` | The id or name of the top unit |
| `modules` | The components: ports, parameters, instances, nets, state machines, truth tables, text, bus interfaces, memory maps |
| `busDefinitions` | Your own bus definitions |
| `settings` | `outputDirectory`, `defaultLanguage`, `timescale` and others |
| `constraints` | `device` (family, part, package), `pins` and `clocks` |
| `simulation` | Simulator, clock, reset, run time, stimulus and the signals of the wave window |
| `debug` | Target, emulator model, step, probe, hardware and SPI setup |
| `toolchains` | Named commands of your own (see below) |
| `revision` | A counter that grows with each save |

All fields except `schemaVersion`, `name`, `top` and `modules` are optional. The types are in
`packages/model/src/index.ts` and `packages/model/src/component.ts`; these files are the source of truth.

### Own toolchain entries

A project can name commands of its own under `toolchains`:

```json
{
  "toolchains": {
    "lint": {
      "kind": "lint",
      "command": "verilator",
      "args": ["--lint-only", "generated/top.sv"]
    }
  }
}
```

`POST /api/tool/run` with `{project, name}` runs one of them. The command must be in `OPENHDL_ALLOWED_TOOLS`. It
runs without a shell, with a time limit, in the data folder (or in `cwd`, a folder inside it). More examples are
in `toolchains/oss-cad-suite/example-toolchains.json`.

## Generated files

**Write generated files** writes these into `<project name>/<Output directory>`:

| Path | Content |
| --- | --- |
| One HDL file for each component | SystemVerilog, Verilog or VHDL, as the language of the component says |
| `regs/<component>_<map>_regs.sv` | The register bank of a memory map (APB4, AXI4-Lite, Wishbone or Avalon-MM front end) |
| `include/<component>_regs.h` | A C header for the registers |
| `doc/<component>_registers.md` | A register page |
| `constraints/<project>.<ending>` | The pin and clock constraints for the device family |
| `debug/<top>_dbg.sv` | The debug probe, when it is switched on |
| `ipxact/` | The IP-XACT documents of the library |

The constraint file follows the device family:

| Family | File |
| --- | --- |
| iCE40 | `.pcf` |
| ECP5, MachXO | `.lpf` |
| Lattice Nexus families (the `-NX` parts, CrossLink, Certus, Avant) | `.pdc` |
| Artix-7, Spartan-7 and the other 7-series | `.xdc` |
| Spartan-6 and Spartan-3 | `.ucf` |
| Gowin | `.cst` |
| Others (Intel parts, for example) | `.qsf` |

For the 7-series, Intel and other families without a timing section in their pin file, the clocks go into a
`.sdc` file beside it.

## Files that can be read and written

| Kind | Formats | Where |
| --- | --- | --- |
| HDL sources | `.v`, `.vh`, `.sv`, `.svh`, `.vhd`, `.vhdl` (module and entity headers are read) | **File > Import HDL files…** |
| Pin and timing files | QSF, SDC, XDC, PCF, LPF, UCF, CST, PDC | **Pins** |
| Vendor projects | Vivado `.xpr`, ISE `.xise`, Quartus `.qsf`, Diamond `.ldf`, Radiant `.rdf`, or a project script | **File > Import vendor project…**, **File > Export for a vendor's tool…** |
| IP-XACT | Import of 2009, 2014 and 2022 documents; export of 1685-2014 | **Library** |
| Waves | VCD | **Simulation**, **Debug** |

## HTTP API

Everything the workbench does with the server goes through this API. Bodies and answers are JSON. Where a
request takes `project`, it is the whole project file as an object. The source of truth is
`apps/server/src/index.ts`.

### State

| Request | Answer |
| --- | --- |
| `GET /api/health` | `ok`, version, data folder and the tool provider |
| `GET /api/toolchains/oss-cad-suite` | The suite's folder and every known tool with path and version |
| `GET /api/pin-configurator` | Whether the pins page was found, and where the server looked |
| `GET /api/hdl/import-capabilities` | Languages, file endings and the tools found for checking |

### Projects

| Request | Body | What it does |
| --- | --- | --- |
| `GET /api/projects` | | Lists the `.ohdl.json` files in the data folder, newest first |
| `GET /api/project/<path>` | | Returns one project |
| `POST /api/project/save` | `{project, path?}` | Saves it; the default path is `<name>/project.ohdl.json` |
| `DELETE /api/project/<path>` | | Deletes the file or folder at that path |
| `POST /api/export` | `{project, directory?, ipxact?}` | Writes the generated files; the default folder is `<name>/generated` |

### Generation, import and checks

| Request | Body | What it does |
| --- | --- | --- |
| `POST /api/hdl/generate` | `{module, project?}` | Returns the HDL of one component |
| `POST /api/hdl/generate-project` | `{project}` | Returns all generated files |
| `POST /api/hdl/parse` | `{source, file?}` | Reads one HDL source into a component |
| `POST /api/hdl/import-project` | `{files: [{path, content}], options?}` | Makes a project from HDL files |
| `POST /api/hdl/reimport-project` | `{files, options?, project}` | Reads the files again into an existing project |
| `POST /api/hdl/import-directory` | `{path, options?}` | The same from a folder on the server (see `OPENHDL_IMPORT_ROOTS`) |
| `POST /api/vendor/import` | `{files: [{path, content}], path?}` | Reads a vendor project |
| `POST /api/vendor/export` | `{project, tool, device?}` | Writes one; `tool` is `vivado`, `ise`, `quartus`, `diamond` or `radiant` |
| `POST /api/ipxact/import` | `{project, files}` | Reads IP-XACT documents into the project |
| `POST /api/ipxact/export` | `{project}` | Returns the IP-XACT documents |
| `POST /api/analyze` | `{project}` | Returns the diagnostics of the integrity checks |
| `POST /api/lint` | `{project}` | Checks the generated sources with Verilator and GHDL |
| `POST /api/crossings` | `{project}` | Returns the clock crossings |

### Flows

| Request | Body | What it does |
| --- | --- | --- |
| `POST /api/sim/run` | `{project, timeoutMs?}` | Generates the testbench, simulates, returns the stages and the VCD |
| `POST /api/synth/run` | `{project, placeAndRoute?, timeoutMs?}` | Synthesises, and places and routes unless `placeAndRoute` is `false` |
| `POST /api/tool/run` | `{project, name, timeoutMs?}` | Runs one of the project's own toolchain entries |

### Debug

One session runs at a time. The calls after `start` take the `id` of the session.

| Request | Body | What it does |
| --- | --- | --- |
| `GET /api/debug/targets` | | Cables and serial ports found, and what the emulator can run |
| `POST /api/debug/start` | `{project, target}` | Builds and starts; `target` is `emulator` or `hardware` |
| `POST /api/debug/step` | `{id, ns}` | Advances the emulator, returns the pins |
| `POST /api/debug/force` | `{id, pin, value}` | Drives an input |
| `POST /api/debug/spi` | `{id, sclk, mosi, miso, cs?, mode, bits, word, halfNs}` | Sends one SPI frame |
| `POST /api/debug/wave` | `{id}` | Returns the waves recorded so far |
| `POST /api/debug/stop` | `{id}` | Ends the session |

An example, with the server on port 4310:

```bash
curl -fsS http://127.0.0.1:4310/api/health
```

## Limits of size and time

| Limit | Value |
| --- | --- |
| Files in one import | 10,000 |
| Size of one import | 100 MiB |
| Simulation time limit | 120 s by default (`timeoutMs`) |
| Compilation time limit | 300 s by default (`timeoutMs`) |

## Licence

MIT. See the file `LICENSE` in the root of the repository.
