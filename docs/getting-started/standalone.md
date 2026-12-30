# Standalone program (no Python needed)

The standalone build is the embeddyn Lab and the whole `embeddyn` command line as one program for Linux and Windows.
It brings its own Python and all of the Lab's dependencies, static pages, examples and catalogs. You do not need
Python, a virtual environment or Node.js to run it. The Lab opens in a window of its own (Electron, which is in the
download), or in your web browser if you prefer.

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

**Embeddyn Lab** in the menu opens the Lab's window (in the folder `desktop`); closing the window ends the Lab.
**Embeddyn Lab in the browser** (Windows), the command `embeddyn` and a double-click on the program itself open it in the browser. Its terminal or console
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
./install.sh                      # ~/.local/opt/embeddyn, the `embeddyn` command in ~/.local/bin, a menu entry,
                                  # then it asks which modules you want: see Choose what you install
./install.sh --modules firmware   # these modules, without asking (all, recommended, small, harness,rf, …)
~/.local/opt/embeddyn/install.sh --uninstall
```

You can also run `./embeddyn` straight from the unpacked folder without installing it.

### Windows

The installer puts the program in `%LOCALAPPDATA%\Programs\Embeddyn` without asking for administrator rights. It
creates these Start menu entries:

- **Embeddyn Lab**, in a window of its own;
- **Embeddyn Lab in the browser**;
- **Embeddyn command prompt**;
- **Uninstall Embeddyn**.

The installer's **Select components** page lists the modules (see [Choose what you install](modules.md)). *Recommended
modules* ticks the usual ones, *Only the Lab* none. The tools of the ticked modules are downloaded at the end, in a
console window that shows the progress. You can change the choice later in the Lab.

The installer has two more options:

- a desktop icon;
- adding `embeddyn` to your user PATH (on by default).

To remove the program, use **Uninstall Embeddyn** or Settings ▸ Apps. Uninstalling also removes the installed tools
and takes the program's folder out of your PATH.

## External tools

The emulator, debuggers, compilers and the web tools the Lab shows in its workspaces are separate programs. Each
release carries them as archives of their own, `embeddyn-service-<tool>-<version>-<platform>`, built from the
submodules (or the pinned upstream release) that version was made with. The installers install them; the
`embeddyn services` command adds, updates or removes them later:

```bash
embeddyn services list                       # what there is, what is installed, where
embeddyn services install                    # the recommended ones (the default), or: all, or names
embeddyn services install renode openocd-studio      # a tool brings what it runs on (here OpenOCD and Node.js)
embeddyn services install all --from ./services      # offline: a folder with the archives and SHA256SUMS
embeddyn services remove fpga-tools
embeddyn services env                        # the variables, to use the tools from a shell of your own
```

| Tool | What it is for | Installed by default |
|---|---|---|
| `renode` | the embeddyn Renode fork: emulates the boards | yes |
| `openocd` | the embeddyn OpenOCD fork: flashes and debugs real boards, dsPIC and C2000 included | yes |
| `arm-gcc` | xPack GNU Arm Embedded GCC with GDB: Cortex-M firmware | yes |
| `gdb-mcu` | GDB and binutils for dsPIC (`pic30-elf`), C28x (`c28x-elf`) and AVR | yes |
| `node` | Node.js, which runs the web tools below | yes |
| `pin-configurator` | the Pins workspace, with a Python of its own (Flask, pdfplumber) | yes |
| `openhdl`, `routecore`, `uidesigner` | the HDL, Harness and UI workspaces | yes |
| `openocd-studio`, `openfpgaloader` | the Debug probe and FPGA loader workspaces (openFPGALoader itself included) | yes |
| `ngspice` | ngspice 47 for the analog parts (Windows; on Linux: `sudo apt install libngspice0`) | yes |
| `solidcraft` | the Mechanical and Fan workspaces (CAD, the flow solver and the fan model) | no |
| `system-monitor` | the Computer workspace (sensors, health and tests of this computer) | yes |
| `fpga-tools` | the YosysHQ OSS CAD Suite: Yosys, nextpnr (about 1.5 GB unpacked) | no |

The tools go into `services/<tool>` of the data folder (`~/.local/share/embeddyn/services`,
`%LOCALAPPDATA%\CodeLayer\embeddyn\services`; `EMBEDDYN_SERVICES_DIR` chooses another). Every archive is checked
against the release's `SHA256SUMS` before it is unpacked. A tool installed for an older version is replaced when you
run `embeddyn services install` again after an update.

The Lab finds a tool in this order:

1. an environment variable that was set before the Lab started;
2. **Lab ▸ Settings ▸ Tools**, which is saved in `lab-settings.yaml` in the data folder;
3. an installed service (`embeddyn services`);
4. the tool on `PATH`.

| Tool | Variable | Lab ▸ Settings ▸ Tools |
|---|---|---|
| Renode | `RENODE_BIN` | Renode |
| OpenOCD | `OPENOCD_BIN` | OpenOCD |
| GDB (`gdb-multiarch`, `arm-none-eabi-gdb`) | `GDB_BIN` | GDB |
| Arm GCC | `ARM_GCC` | Arm GCC |
| Node.js (the HDL, harness and UI designer services) | `EMBEDDYN_NODE` | Node.js |
| ngspice (folder with the shared library) | `NGSPICE_HOME` / `NGSPICE_LIBRARY` | ngspice folder |
| Webots | `WEBOTS_HOME` | Webots folder |

Saving the Settings page takes effect at once: tools started after that use the new paths. An empty field goes back
to the installed service. `embeddyn mechatronics doctor` lists what it finds. Webots is not among the services: install
it from Cyberbotics and set `WEBOTS_HOME`. See [Installation](installation.md#external-simulators) for the versions
each tool needs.

Without the `pin-configurator` service, the **Pins** workspace runs the bundled pin configurator with a system Python 3
that has Flask and pdfplumber (`PIN_CONFIGURATOR_PYTHON` chooses which).

### Building the tools

The **Services** workflow (`.github/workflows/services.yml`, run by the release) builds every archive with
`tools/services/build.py`. Upstream releases are pinned at the top of that file and checked against their published
SHA-256: Node.js, the Arm toolchain, the OSS CAD Suite, ngspice, and the standalone Python of the pin configurator.
The rest is built from the submodules on the OS it is for. It then installs all of them with `embeddyn services install`
on Linux and Windows and runs each one (`tools/services/check.py`).

```bash
python tools/services/build.py node --platform windows-x86_64 --out dist/services   # any host
python tools/services/build.py openocd --out dist/services                          # on the OS it is for
python tools/services/pack.py openocd ./my-openocd --out dist/services              # a folder you built yourself
```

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
