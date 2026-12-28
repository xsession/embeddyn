# GUI reference

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openFPGALoader/docs/guide/gui-reference.md. Do not edit here. -->
!!! info "This page belongs to openFPGALoader"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/guide/gui-reference.md`](https://github.com/xsession/openFPGALoader/blob/1755e692545747c56ca82c7aeab93d2a28ed6c04/docs/guide/gui-reference.md). To change it, change it there.


This page describes every part of the **Control Center**: the screen, the
seven pages, the files it keeps, its link parameters, its environment
variables and its HTTP API. For a guided first run see
[GUI first steps](guide-gui-first-steps.md). For how to get and package the
application see [GUI app](guide-gui.md).

The source of truth is the code in `gui/`: the pages are in
`gui/src/App.tsx`, the server in `gui/server/index.ts`, and the mapping
from form fields to command-line options in `gui/shared/command.ts`.

## The screen

| Part | Where | What it is for |
|---|---|---|
| Top bar | top | The seven pages as tabs, the engine's state, **Clear form**, **Stop** (only while a job runs) and the run button. A number on a tab says how many options of that page are not at their defaults: they are in the command even while another page is open. |
| Engine state | top bar | A green dot with the version of `openFPGALoader`, or a red dot with **not found**. A click opens **Settings**. |
| Run button | top right | Names what it will do: **Load into SRAM**, **Write to flash**, **Read flash to file**, **Run** (automatic mode) or **Run diagnostics**. **Ctrl+Enter** presses it. |
| Status line | under the top bar | One line with the result of the job in view, then the reasons why the run button is off (blockers) and things to know before you run (warnings). |
| Result | in the status line | How the job in view ended: *Done in … s*, *Stopped*, or *Failed (exit code …)* with the last output line. |
| Command | strip above the output | The exact command line for the current form, with **Copy**. |
| Console | bottom | Three panels that you can resize: **Jobs** (the last eight), **Commands sent** and the live output. They take all the height the page's cards leave. **Hide output** folds them away. A **?** beside a field's name means the field has an explanation: rest the pointer on it. |

Right-click a programmer card, a command, the console or a catalog for a
menu with copy actions.

One form feeds all pages. A field that you set on **Flash** or
**Hardware** is part of the command that the run button starts on any
page.

## The pages

### Program

![The Program page: programmer, bitstream, operation, and the command below them](assets/docs-guide-images-program.png)

Three steps on one page.

1. **Programmer.** **Find connected** lists the USB probes
   and runs a read-only `--detect` on each. **Board** and **Cable** accept
   typed names and suggest the names your executable knows.
2. **Bitstream.** The file to load, with **Browse** and **Upload**. The
   page shows size and date, and for known formats what the image says
   (part, design, date, IDCODE, encryption, compression, SHA-256).
   **More file options** holds **Secondary bitstream**, **File type** and
   **FPGA part**.
3. **Operation.** One of four modes, plus **Verify write** and
   **Reset after operation**. **More target options** holds **Device**,
   **JTAG frequency**, **Chain index** and **Memory offset**.

| Mode | What it does |
|---|---|
| **Load into SRAM** | Runs at once; gone after power-off. |
| **Write to flash** | Stays after power-off; slower. Asks before it starts. |
| **Read flash** | Saves the flash contents to a file. The bitstream field becomes the **Output file**. |
| **Automatic** | openFPGALoader picks from the file. |

### Hardware

![The Hardware page](assets/docs-guide-images-hardware.png)

How the cable is reached. **Transport** switches DFU mode, SPI mode and
the read edge, and holds the IP address, port and pin mapping.
**Probe selector** picks one probe by vendor ID, product ID, cable index,
bus/device, USB serial or FTDI channel. **Probe firmware and chain** sets
a spiOverJtag bridge bitstream, probe firmware, and extra non-FPGA devices
in the JTAG chain (one per line: `hex_idcode,irlen,name`).

### Flash

![The Flash page](assets/docs-guide-images-flash.png)

Options for non-volatile memory. **Flash geometry** holds the target
flash (primary, secondary, both), the dump format (Intel HEX or raw
binary), quad mode, external flash type, flash sector and read size.
**Protection and erase** holds **Protect area**,
**Unprotect flash blocks** and **Bulk erase flash**.

!!! warning
    Bulk erase, protection changes and flash writes change memory that
    survives power-off. Read the generated command before you run it.

### Diagnostics

![The Diagnostics page](assets/docs-guide-images-diagnostics.png)

Looks at the hardware without loading a design.

- **Scan USB programmers** lists the probes, as on the Program page.
- **Discovery options** adds **Detect FPGA**, **Scan USB probes**,
  **Read Xilinx DNA**, **Read Xilinx XADC** and a status register read to
  the form. While one of them is on, the run button reads
  **Run diagnostics** and does those instead of programming.
- **One-click diagnostics** starts a job at once: **Scan USB**,
  **Detect FPGA**, **Detect flash**, and **Why did it not start?**

**Why did it not start?** reads the status register of a Xilinx 7-series
FPGA and explains in words why DONE is low: wrong IDCODE, failed
checksum, decryption failure, mode pins set to JTAG only, an empty flash,
and so on. The same explanation appears after a failed load.

### XVC + MCU

![The XVC + MCU page](assets/docs-guide-images-xvc-mcu.png)

**Start XVC server** runs openFPGALoader as a Xilinx Virtual Cable server
on the given IP address and port (default `3721`).
**Microcontroller integration** holds the MCU firmware file, the Gowin
user flash file and **Connect JTAG to MCU**.

### Catalogs

![The catalogs of boards, cables, FPGAs and flash chips](assets/docs-guide-images-catalogs.png)

Shows what your executable supports: **Boards**, **Cables**, **FPGAs**
and **SPI flash**, read live with `--list-boards`, `--list-cables`,
`--list-fpga` and `--list-flash`. A filter box keeps only the lines that
contain your text. **Refresh** reads the list again.

### Settings

**Engine executable** sets the path of `openFPGALoader`, with
**Save and test**, **Browse executable** and **Retest**. It also shows the
status, the resolved path, the version and the platform.
**CLI utility output** runs `--version` and `--help` into the console.
**Verbosity** sets the verbose level and the quiet and verbose switches.

## Files and where things are kept

| What | Where |
|---|---|
| Executable path from Settings | `.openfpgaloader-gui.json` in the data folder |
| Uploaded files | `uploads/` in the data folder |
| Job history (one JSON file per job, the newest 200) | `jobs/` in the data folder |
| The form, recent files, panel sizes | the browser's local storage |

The data folder is `gui/` when you run from source. The desktop
application uses a `backend` folder below Electron's per-user `userData`
directory. `OFL_DATA_DIR` overrides both.

Relative file paths in the form are taken from the repository root in
browser mode, and from your home folder in the desktop application.

A job that was running when the server ended is listed as *Stopped*, with
a note that its result is not known.

## Link parameters

A link can open the page with fields already filled in. Nothing runs
until you press the run button.

| Parameter | Effect |
|---|---|
| `?file=<path>` | Sets the bitstream. Clears the kept board and FPGA part and selects **Load into SRAM**. |
| `?part=<name>` | Sets the FPGA part, for example `xc7a35tcsg324`. |
| `?board=<name>` | Sets the board, for example `arty`. |
| `?cable=<name>` | Sets the cable, for example `digilent_hs2`. |
| `?mode=<mode>` | `write-sram`, `write-flash`, `dump-flash` or `auto`. `dump-flash` is ignored together with `file`. |
| `?tab=<page>` | Opens `program`, `hardware`, `flash`, `diagnostics`, `xvc`, `catalogs` or `settings`. |
| `?embed=1` | Hides the brand block in the side bar. |

## Environment variables

| Variable | Read by | Meaning |
|---|---|---|
| `PORT` | server | Port to listen on. Default `8787`. |
| `OPENFPGALOADER_EXECUTABLE` | server, `npm run sync:runtime` | The executable to use, after the path saved in Settings. |
| `OPENFPGALOADER_DATA_DIR` | server | Passed on to openFPGALoader. When unset, the server sets it to `share/openFPGALoader` beside the executable, if that folder exists. |
| `OFL_DATA_DIR` | server | Folder for settings, uploads and jobs. |
| `OFL_REPO_ROOT` | server | Folder that relative paths start from, and that openFPGALoader runs in. |
| `OFL_GUI_ROOT` | server | Folder that holds `dist/public` and `runtime`. |
| `OFL_EMBED_ORIGINS` | server | Space-separated loopback origins that may show the page in a frame. Without it the page refuses frames. |
| `OPENFPGALOADER_BUILD` | `npm run sync:runtime` | `0` stops the script from building an executable when none is found. |
| `OPENFPGALOADER_BUILD_PRESET` | `npm run sync:runtime` | The CMake preset for that build. |

## npm scripts

Run these in `gui/`. The full list is in `gui/package.json`.

| Command | What it does |
|---|---|
| `npm run dev` | Server with reload on port 8787 and the Vite page on port 5173. |
| `npm run build` | Builds the server, the page (`dist/public`) and the Electron bundles. |
| `npm start` | Runs the built server; open `http://127.0.0.1:8787`. |
| `npm run desktop` | Syncs the runtime, builds, and opens the Electron window. |
| `npm run sync:runtime` | Copies an openFPGALoader executable into `runtime/`. |
| `npm test` | Runs the tests in `gui/tests/`. |
| `npm run pack`, `npm run dist` | Packages the desktop application into `gui/release/`. |

## HTTP API

The page talks to a small JSON API. It listens on `127.0.0.1` only and
rejects requests from origins that are not loopback addresses.

| Method and path | Purpose |
|---|---|
| `GET /api/health` | Is the executable found? Returns the path, version and platform. |
| `POST /api/config` | Saves `executablePath`. |
| `POST /api/preview` | Body `{ form }`. Returns the arguments and the command line, without running. |
| `GET /api/catalog/:kind` | `kind` is `boards`, `cables`, `fpga` or `flash`. Returns the list output. |
| `POST /api/programmers/scan` | Runs `--scan-usb` and matches each probe to cable profiles. |
| `POST /api/programmers/detect` | Body `{ cable, usbSerialNum, busdevNum }`. Runs `--detect` on one probe. |
| `GET /api/file?path=` | Does the file exist? Size, date, and what the image says. |
| `POST /api/browse` | Body `{ save, name }`. Opens the file dialog of the operating system. |
| `POST /api/upload` | Multipart field `file`. Stores it in `uploads/` and returns its path. |
| `POST /api/jobs` | Body `{ form }` or `{ utility: "help" \| "version" }`. Starts a job. |
| `GET /api/jobs` | All jobs, newest first. |
| `GET /api/jobs/:id/events` | The job's output as Server-Sent Events. |
| `POST /api/jobs/:id/stop` | Stops a running job. |

The command line itself is documented in the
[CLI reference](guide-cli-reference.md).

## Troubleshooting the GUI

These are messages of the Control Center. For messages printed by
openFPGALoader in the console, see [Troubleshooting](guide-troubleshooting.md).

| You see | Cause and fix |
|---|---|
| `Node.js 20+ not found` from the starter | Install Node.js 20 or newer and run the starter again. |
| `server did not answer on port 8787` from the starter | The server did not start, or the port is taken. Read the output above the message, or set another `PORT`. |
| `Electron is not installed` from the starter | The Electron download did not finish. Run the command the message names, or use `./starter.sh --browser`. |
| A red dot with **not found** in the top bar, *openFPGALoader was not found.* | No executable was found. Open **Settings**, enter the full path and press **Save and test**. |
| *"…" is not a board this openFPGALoader knows.* (or cable) | The name is not in `--list-boards` or `--list-cables` of your executable. Pick a suggested name, or check **Catalogs**. |
| *There is no file at …* | The bitstream path is wrong. Relative paths start at the folder described under [Files](#files-and-where-things-are-kept). Use **Browse**. |
| *No USB programmer found. Check the cable and the USB permissions (udev rules).* | Nothing answered `--scan-usb`. Check the cable; on Linux install the udev rules, see [Install](guide-install.md#cable-permissions-linux-udev). |
| *Open failed: …* on a programmer card | The probe is listed but cannot be opened: a missing driver or missing permissions. |
| *openFPGALoader has no cable profile for …* | The USB device is not a cable this tool supports. It may be a probe for other tools. |
| *Choose a cable profile for the programmer first.* | Several cable profiles fit this probe. Pick one in **Cable profile** on the card. |
| *No FPGA detected in the JTAG chain.* | The cable works, but no chip answered. Check the board power and the JTAG wiring. |
| *Built for another chip: the image wants IDCODE …* | The bitstream was built for another part than the one detected. Build it for this part, or select the right board. |
| *Diagnostics are switched on (…)* | A switch on **Diagnostics** is on, so the run button does that instead of programming. Switch it off there. |
| *No file dialog here: on Linux install zenity or kdialog, or type the path.* | **Browse** needs `zenity` or `kdialog` on Linux. Install one, or type the path. |
| `Cross-origin access denied` | The API was called from a page that is not on a loopback address. Open the Control Center at `127.0.0.1` or `localhost`. |
| The page stays empty in a frame | Frames are refused unless `OFL_EMBED_ORIGINS` names the embedding origin. |

## Licence

The Control Center is part of openFPGALoader and is released under the
Apache License 2.0; see `LICENSE` in the repository root.

## Inside embeddyn

embeddyn shows the Control Center in its Lab, in the **FPGA loader**
workspace. The Lab starts the bundled server and opens the page in a
frame, using `OFL_EMBED_ORIGINS`. Its HDL workspace opens the page with
a `?file=` link after a build, so the new bitstream is already chosen.
