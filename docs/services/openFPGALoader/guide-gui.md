# GUI app — openFPGALoader Control Center

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openFPGALoader/docs/guide/gui.md. Do not edit here. -->
!!! info "This page belongs to openFPGALoader"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/guide/gui.md`](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/guide/gui.md). To change it, change it there.


The **Control Center** is a desktop application (Electron) that wraps the
CLI: pick a programmer and a bitstream in a form, watch the command it will
run, and stream stdout/stderr live — no command line required. The same
backend also serves a browser UI.

```mermaid
flowchart LR
    ui["React UI<br/>(browser or Electron window)"] --> api["Express API<br/>127.0.0.1 only"]
    api --> exe["openFPGALoader<br/>argv array — no shell"]
    exe --> hw["cable → FPGA / flash"]
```

New here? Follow [GUI first steps](guide-gui-first-steps.md). Every page, link
parameter, environment variable and API route is listed in the
[GUI reference](guide-gui-reference.md).

## Get it

- **Windows / Linux installers and portable builds** ship in the
  [GitHub releases](https://github.com/xsession/openFPGALoader/releases)
  (`openFPGALoader Control Center-*-windows-x64.exe`, `*-portable.exe`,
  `*-linux-*.AppImage` / `.tar.gz`). The package bundles the matching
  openFPGALoader executable **and** its `share/openFPGALoader` data
  (bridges, firmware, drivers), so it works standalone.
- **From source** (development):

```bash
cd gui
npm install
npm run dev        # Vite UI + backend with hot reload
npm run desktop    # Electron window (downloads Electron on first run)
```

On Windows, `start-gui.bat` at the repository root launches the packaged
build when present, else builds and starts the dev app.

From source you need Node.js 20 or newer. `npm run dev` serves the page at
`http://127.0.0.1:5173`; the backend listens on `127.0.0.1:8787` (set
`PORT` to change it). `gui/starter.sh` and `gui/starter.bat` install,
build and launch in one step; `--browser` opens the page in a browser
instead of an Electron window, and `--check` only verifies the set-up.

## What it does

- **Program page** — three steps: pick the programmer (auto-detected USB
  probes offer their maker's boards in one click), pick the bitstream
  (size/date shown, recent files offered), choose the operation
  (Load SRAM / Write flash / Read flash). Run stays disabled with the
  reason until everything needed is present; flash writes ask for
  confirmation.
- **Catalog browser** — live `--list-boards`, `--list-cables`,
  `--list-fpga`, `--list-flash` data; per-probe chain detection.
- **Command preview + log** — see the exact argv before running and the
  exact command after; job history and a streaming console.
- **Utilities** — `--detect`, `--scan-usb`, `--version`, `--help` from the
  UI.

## Executable configuration

The backend resolves the CLI in this order:

1. Path saved in **Settings**
2. `OPENFPGALOADER_EXECUTABLE` environment variable
3. Repository build outputs (`build/`, `out/build/…`)
4. The staged runtime bundle (`gui/runtime/` or the packaged
   `resources/runtime/`)
5. `openFPGALoader` on `PATH`

When the resolved executable has a `share/openFPGALoader` directory beside
it (as packaged builds do), the backend exports `OPENFPGALOADER_DATA_DIR`
to it automatically — the bundled CLI finds its bridges and firmware
without an installed prefix.

!!! note
    Uploads and settings persist under Electron's per-user `userData`
    directory, not inside the installation folder.
