# Install and start

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/astro_ui_designer/docs/tutorials/getting_started.md. Do not edit here. -->
!!! info "This page belongs to Universal UI Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/tutorials/getting_started.md`](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/tutorials/getting_started.md). To change it, change it there.


This tutorial starts the local designer and explains how to open the desktop window or the VS Code version.

## Requirements

- Node.js 22 or newer and npm.
- A modern Chrome- or Chromium-based browser for browser mode.
- Python with Tkinter and a graphical display only when using Tkinter live preview.

## Start in a browser

1. Open a terminal in the project folder and install dependencies:

   ```sh
   npm install
   ```

2. Start the designer:

   === "Linux / macOS"

       ```sh
       ./start_designer.sh
       ```

   === "Windows"

       ```bat
       start_designer.bat
       ```

3. The host opens the application in your browser. It also prints a link of the form `http://127.0.0.1:8766/?token=…`. If no browser opens, or you want another browser, open that link. The plain address without the token shows a locked page: the token is what proves that the page was opened by you and not by another program on the computer. Each start creates a new token, so treat the link like a password and do not share it.
4. Stop the host with `Ctrl+C` in the terminal.

Pass `--no-browser` to start the host without opening a window. `--help` lists the starter options. `npm start` is an alternative browser launcher.

## Start the desktop app

Run `./start_electron.sh` (Linux and macOS) or `start_electron.bat` (Windows). The first start installs the dependencies, including the Electron runtime of about 100 MB. Later starts open the app directly.

- `--install` reinstalls the dependencies first.
- `--smoke-test` starts the app, checks that the window loads, and quits.
- `--help` lists the options. Every other argument is passed to Electron.

`./start_designer.sh --desktop`, `start_designer.bat --desktop` and `npm run desktop` also start the desktop app, but they do not install Electron for you.

**Linux sandbox.** Ubuntu 23.10 and later block the user namespaces that Chromium's sandbox needs. In that case `start_electron.sh` stops before launching and prints a one-time fix: an AppArmor profile for the project's Electron binary or, on Linux filesystems, a setuid `chrome-sandbox`. On NTFS, FAT or exFAT drives only the AppArmor profile works. You can also start with `./start_electron.sh --no-sandbox`; the app only loads its own local pages. The desktop host uses port `18766`. Set `ASTRO_UI_DESIGNER_DESKTOP_PORT` before launch if that port is occupied; keep the chosen port stable to retain the desktop origin's local storage.

`npm run desktop:pack` creates an unpacked application under `release/`, and `npm run desktop:dist` builds packages for the current platform. CI artifacts are unsigned unless a separate signing setup is added.

## VS Code

Build the extension with `npm run package:vscode`, install the generated VSIX from `vscode-extension/dist/`, then run **Universal UI Designer: Open Designer** from the Command Palette.

Next: [make your first edit](tutorials-first-design.md).
