# GUI first steps

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openFPGALoader/docs/guide/gui-first-steps.md. Do not edit here. -->
!!! info "This page belongs to openFPGALoader"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/guide/gui-first-steps.md`](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/guide/gui-first-steps.md). To change it, change it there.


This page takes you from a fresh checkout to a first run of the
**Control Center**. You need about ten minutes. Steps 1 to 4 work without
any hardware. Steps 5 to 7 need a programmer cable and a board.

!!! note "What you need"
    - Node.js 20 or newer, with `npm` (the starter script checks this).
    - An `openFPGALoader` executable: built from this repository
      (see [Install](guide-install.md)) or already on your `PATH`.
    - On Linux, the udev rules from
      [Install](guide-install.md#cable-permissions-linux-udev), or the cable
      cannot be opened.

## 1. Start the Control Center

Pick one way to start it. All commands run in the `gui/` folder.

| You want | Command | Opens |
|---|---|---|
| A desktop window | `./starter.sh` (Windows: `starter.bat`) | An Electron window |
| A browser page | `./starter.sh --browser` | `http://127.0.0.1:8787/` |
| Development with hot reload | `npm install`, then `npm run dev` | `http://127.0.0.1:5173` |
| Only check the set-up | `./starter.sh --check` | Nothing; it prints the status |

```bash
cd gui
./starter.sh --browser
```

The starter installs the dependencies (`npm ci`) and builds the app
(`npm run build`) only when needed. The first start therefore takes longer.

**You should see:** the line
`openFPGALoader Control Center: http://127.0.0.1:8787/` in the terminal,
and the page in your browser. The left side lists seven pages:
**Program**, **Hardware**, **Flash**, **Diagnostics**, **XVC + MCU**,
**Catalogs** and **Settings**.

!!! note
    The port is `8787` unless you set the `PORT` environment variable.
    The server listens on `127.0.0.1` only, so the page is not reachable
    from other computers.

## 2. Check that the engine was found

Look at the bottom of the left side bar.

- **Engine ready**, with a version below it: the Control Center found
  `openFPGALoader`. Go to step 3.
- **Engine unavailable**: open **Settings**, type the full path of the
  executable into **openFPGALoader executable**, and press
  **Save and test**. **Browse executable** opens a file dialog instead.

**You should see:** in **Settings**, **Status** says *Available* and
**Resolved path** shows the executable that will be used.

## 3. Look at what your build supports

Open **Catalogs**. Press **Boards**, **Cables**, **FPGAs** or
**SPI flash**. The page runs `--list-boards`, `--list-cables`,
`--list-fpga` or `--list-flash` and shows the output.

Type a few letters into the filter box, for example `xc7a` or `winbond`.

**You should see:** only the lines that contain your text. These lists come
from your own executable, so they are always right for your build.

## 4. Read a bitstream without loading it

Open **Program**. In step 2 of the page (**Bitstream**), press **Browse**
and choose a bitstream. If you have none yet, the repository ships Xilinx
`.bit` files that you can inspect, for example
`spiOverJtag/spiOverJtag_xc6slx45csg324.bit`.

**You should see:** under the field, the size and the date of the file.
For Xilinx `.bit`, `.bin` and `.mcs`, Lattice ECP5 `.bit` and Gowin `.fs`
files a small table follows: **Format**, **Built for** (the part),
**Design**, **Built on**, **IDCODE** and **SHA-256**, as far as the file
holds them.

Now look at the dark strip near the bottom, **Generated command**. It
always shows the exact command line that **Run** would start. Change a
field and watch the command change. Nothing has touched hardware so far.

!!! warning
    The `spiOverJtag` files are helper designs for flash programming.
    Use them here only to look at the image table. Do not load one into a
    board that it was not built for.

## 5. Find the programmer

Plug in the cable and power the board. On **Program**, step 1
(**Programmer**), press **Find connected programmers**.

The Control Center runs `--scan-usb`, shows one card per USB probe and
then asks each probe which FPGA it sees with `--detect`. This is a
read-only scan of the JTAG chain. It changes nothing on the board.

**You should see:** a card with the product name, **Bus/device**,
**Probe type** and **Serial**. Below it, the detected FPGA with its
`idcode`. When exactly one programmer answers, the form is filled in for
you: cable or board, serial number and chain index.

If the card offers board names (**Boards with the detected FPGA:**), click
yours. A board name sets the cable and the FPGA part in one go.

## 6. Load the design into SRAM

In step 3 (**Operation**), keep **Load into SRAM**. This is the safe
choice: the design runs at once and is gone after power-off.

The big button at the top right now reads **Load into SRAM**. While
something is missing, the button is off and a line above the page says
why, for example *Choose a bitstream.* Press the button, or press
**Ctrl+Enter**.

**You should see:** the console at the bottom fills with the output of
openFPGALoader. A line under the title then says *Done in … s*. On a
failure it says *Failed (exit code …)* with the last output line.

If the image was built for another chip than the one found in step 5,
the button stays off and the **Fits the board** row explains it.

## 7. Write it to flash (optional)

Choose **Write to flash** and press the button. Because flash keeps its
contents after power-off, the Control Center first shows the command and
asks you to confirm. Switch on **Verify write** to check the flash after
writing.

**You should see:** the confirmation question, then the erase, write and
verify progress in the console.

## Where to go next

- [GUI reference](guide-gui-reference.md): every page, the link parameters,
  the HTTP API and GUI troubleshooting.
- [Usage tutorial](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/guide/usage.md): the same operations on the command line.
- [Troubleshooting](guide-troubleshooting.md): when openFPGALoader itself
  reports an error.
