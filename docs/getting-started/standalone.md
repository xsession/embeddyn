# Standalone program (no Python needed)

The standalone build is the embeddyn Lab and the whole `embeddyn` command line as one program for Linux and Windows.
It brings its own Python and all of the Lab's dependencies, static pages, examples and catalogs. You do not need
Python, a virtual environment, Node.js or Electron to run it. The Lab still opens in your web browser.

| Download | Platform | Install |
|---|---|---|
| `embeddyn-<version>-linux-x86_64.tar.gz` | Linux x86-64 (glibc 2.35+, e.g. Ubuntu 22.04+) | unpack, `./install.sh` (per user, no root) |
| `embeddyn-<version>-linux-x86_64.AppImage` | Linux x86-64 | `chmod +x` it and run it (needs libfuse2) |
| `embeddyn-<version>-windows-x64-setup.exe` | Windows 10/11 x64 | run it: per user, no administrator rights |
| `embeddyn-<version>-windows-x64.zip` | Windows 10/11 x64 | unpack anywhere and run `embeddyn.exe` (portable) |
| `embeddyn-onefile` / `embeddyn-onefile.exe` | either | a single file: unpacks itself on each start (slower start) |

To get these files, download them from the **Standalone builds** workflow run (GitHub ▸ Actions ▸ Standalone builds
▸ the artifacts), or build them yourself (see [Building](#building) below).

## Using it

```bash
embeddyn                          # no arguments: the Lab on http://127.0.0.1:8710, opened in the browser
embeddyn lab project.yaml --port 8800
embeddyn mechatronics --help      # every other command of the embeddyn CLI
```

The menu entry (**Embeddyn Lab**) and a double-click start `embeddyn` with no arguments. Its terminal or console
window shows the Lab's address. Close that window, or press Ctrl+C, to stop the Lab. If a Lab is already running on
port 8710, a second start just opens it in the browser again. If port 8710 belongs to another program, the Lab takes
a free port instead.

Your projects, parts and settings live outside the program: on Linux in `~/.local/share/embeddyn`, on Windows in
`%LOCALAPPDATA%\CodeLayer\embeddyn`. `EMBEDDYN_LOCAL_DATA_DIR` chooses another folder. Updating or uninstalling the
program keeps them.

### Linux

```bash
tar xzf embeddyn-0.2.0-linux-x86_64.tar.gz
cd embeddyn-0.2.0-linux-x86_64
./install.sh                      # ~/.local/opt/embeddyn, the `embeddyn` command in ~/.local/bin, a menu entry
~/.local/opt/embeddyn/install.sh --uninstall
```

You can also run `./embeddyn` straight from the unpacked folder without installing it.

### Windows

The installer puts the program in `%LOCALAPPDATA%\Programs\Embeddyn` without asking for administrator rights. It
creates these Start menu entries:

- **Embeddyn Lab**;
- **Embeddyn command prompt**;
- **Uninstall Embeddyn**.

The installer has two options:

- a desktop icon;
- adding `embeddyn` to your user PATH (on by default).

To remove the program, use **Uninstall Embeddyn** or Settings ▸ Apps. Uninstalling also takes the program's folder
out of your PATH.

## External tools

Emulators, debuggers and toolchains are **not** bundled. They are large, they come with their own licences, and
you will often want a specific build of them. The Lab finds them in this order:

1. an environment variable that was set before the Lab started;
2. **Lab ▸ Settings ▸ Tools**, which is saved in `lab-settings.yaml` in the data folder;
3. the tool on `PATH`.

| Tool | Variable | Lab ▸ Settings ▸ Tools |
|---|---|---|
| Renode | `RENODE_BIN` | Renode |
| OpenOCD | `OPENOCD_BIN` | OpenOCD |
| GDB (`gdb-multiarch`, `arm-none-eabi-gdb`) | `GDB_BIN` | GDB |
| Arm GCC | `ARM_GCC` | Arm GCC |
| Node.js (the HDL, harness and UI designer services) | `EMBEDDYN_NODE` | Node.js |
| ngspice (folder with the shared library) | `NGSPICE_HOME` / `NGSPICE_LIBRARY` | ngspice folder |
| Webots | `WEBOTS_HOME` | Webots folder |

Saving the Settings page takes effect at once: tools started after that use the new paths. `embeddyn mechatronics
doctor` lists what it finds. See [Installation](installation.md#external-simulators) for the versions each tool needs.

The **Pins** workspace runs the bundled pin configurator with a system Python 3 that has Flask and pdfplumber
(`PIN_CONFIGURATOR_PYTHON` chooses which). The standalone program cannot run it with its own Python.

## Building

`tools/deploy.py` is the single entry point. It uses PyInstaller with
`packaging/standalone/embeddyn.spec`, which shares its list of bundled resources with the Electron app's backend
(`packaging/build_desktop.py`). PyInstaller does not cross-compile, so build each platform on its own OS.

```bash
pip install -r packaging/requirements-studio.txt pyinstaller -e .
python tools/deploy.py check                                  # spec, installer script, desktop entry, workflow
python tools/deploy.py build --package                        # dist/standalone/: the folder + tar.gz (or zip + setup.exe)
python tools/deploy.py build --onefile --package --out DIR --work DIR
python tools/deploy.py smoke dist/standalone/embeddyn/embeddyn   # start it: CLI, -c/-m, the Lab over HTTP
```

| Output | Made when |
|---|---|
| `embeddyn/` (one-folder build: `embeddyn[.exe]` + `_internal/`) | always |
| `embeddyn-onefile[.exe]` | `--onefile` |
| Linux `.tar.gz` | `--package` on Linux |
| Linux `.AppImage` | `--package` on Linux, with `appimagetool` on `PATH` or in `$APPIMAGETOOL` |
| Windows `.zip` | `--package` on Windows |
| Windows `-setup.exe` | `--package` on Windows, with Inno Setup 6 (`iscc` on `PATH`, in `$ISCC` or its default folder) |

The program behaves like an interpreter for `embeddyn -m module …`, `embeddyn -c code` and `embeddyn script.py`.
This matters because the Lab starts some helpers with `sys.executable`, and in a frozen build that is the program
itself. Those helpers then run the modules bundled with it.

The [Standalone builds workflow](https://github.com/xsession/embeddyn/blob/main/.github/workflows/standalone.yml)
builds Linux (on Ubuntu 22.04, for an older glibc) and Windows. It runs `check`, builds with `--onefile --package`,
smoke-tests both programs and uploads the files. It runs on pull requests that touch the Lab or the packaging, and
by hand (**Run workflow**). Other workflows can call it with `workflow_call`. With
[act](https://github.com/nektos/act) and Docker you can run the Linux job locally:
`act -W .github/workflows/standalone.yml -j build --matrix target:linux`.

The tests are in `tests/local/test_standalone.py`. To run the smoke test against a program you built, set
`EMBEDDYN_STANDALONE_PROGRAM=dist/standalone/embeddyn/embeddyn`.

## Compared with the other ways to install

The [Deployment](../DEPLOYMENT_LOCAL.md) page lists all of them. In short:

- The **Electron desktop app** uses the same frozen backend and shows the Lab in its own window. It needs a larger
  download, and Node.js to build.
- The **checkout installers** (`install-linux.sh`, `install-windows.ps1`) use a venv and follow `git pull`.
- The **standalone program** is the smallest self-contained option, and the only one of them that also carries
  the whole command line.
