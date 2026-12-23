# OpenOCD Studio: from probe to debug

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openocd/docs/studio/getting_started.md. Do not edit here. -->
!!! info "This page belongs to OpenOCD and debug extensions"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/studio/getting_started.md`](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/studio/getting_started.md). To change it, change it there.


OpenOCD Studio is the graphical front end of this fork. It lives in the `gui/` folder. You pick a probe and
a chip, it starts OpenOCD for you, and you flash and debug with buttons instead of typed commands.

This page takes you from "I plugged in a probe" to "my program is flashed and halted". It takes about ten
minutes.

## What you need

| Thing | Version | Why |
|---|---|---|
| Node.js with npm | 20 or newer | runs the Studio and builds its page |
| An `openocd` program | built from this fork, or any OpenOCD on the path | does the real work |
| A debug probe and a board | for example a NUCLEO board with its on-board ST-LINK | the hardware |

!!! note "Where does `openocd` come from?"
    Build it from this repository (see [Prerequisites](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/getting_started/prerequisites.md) and the commands
    in the repository `README.md`), or install a package. The Studio looks for the program in this order:
    the `OPENOCD_BIN` environment variable, a packaged binary under `artifacts/`, then `openocd` on the path.
    You can also type a full path in the **OpenOCD executable** field.

On Linux the probe must be usable without `sudo`. Install the udev rules once:

```bash
sudo cp contrib/99-openocd-probes.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
```

Then unplug the probe and plug it in again. On Windows see [Windows notes](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/getting_started/windows.md).

## Start the Studio

Open a terminal in the `gui/` folder.

=== "Linux and macOS"

    ```bash
    ./starter.sh            # its own window (Electron)
    ./starter.sh --browser  # in your web browser instead
    ```

=== "Windows"

    ```bat
    starter.bat
    starter.bat --browser
    ```

The starter checks Node.js, installs the dependencies (`npm ci`) and builds the page (`npm run build`) the
first time. Later starts are fast.

| Option | What it does |
|---|---|
| (none) | install and build if needed, then open the desktop window |
| `--browser` | run the server and open `http://127.0.0.1:4500/` in a browser |
| `--check` | install and build only; do not start |
| `--rebuild` | build again before starting |
| `--help` | print this list |

With `--browser` the address is `http://127.0.0.1:4500/`. Set `OPENOCD_GUI_PORT` to use another port.

**What you should see:** the **Overview** page with a card named *Getting started* and three numbered steps.
In the top bar the dot next to **Bridge** is lit.

## Walkthrough: flash and debug a NUCLEO-L476RG

The example uses files that ship in this repository: the board file `tcl/board/st_nucleo_l4.cfg` and the
small LED program in `examples/st/fw/`. Any other board works the same way; only the names change.

### 0. Build the example program (once)

You need an `arm-none-eabi-gcc`. From the repository root:

```bash
ARM_GCC_BIN=/path/to/arm-none-eabi/bin examples/st/fw/build.sh
```

This writes `examples/st/fw/build/nucleo-l476rg.elf`. If you have your own `.elf`, `.hex` or `.bin`, skip
this step and use that file.

### 1. Plug in the board and find the probe

1. Connect the board with a USB cable.
2. Open **Session Setup** in the left menu.
3. In the card *Detected programming interfaces* press **Scan and identify chips**.

**What you should see:** one entry per probe with its USB ID and serial number, and below it a green line
*Chip: ...* with the chip that answered. The scan only reads ID registers. It does not halt or reset the
chip.

!!! note
    If exactly one chip is found, the **Debug interface** and **Target** fields are filled in for you.
    If several fit, press the **Use ... + ...** button of the one you want.

### 2. Check the session

On the left, *Session configuration* now shows **Interface + target** with both fields filled. You can also
choose them by hand:

- **Board config**: one file for a known board. Type `nucleo l4` and pick `st_nucleo_l4.cfg`.
- **Interface + target**: one file for the probe, one for the chip. Type part of a name to filter the list.
- **Custom scripts**: your own `.cfg` files, separated by spaces.

**What you should see:** the card *Launch and connection* shows the exact command, for example
`openocd -s <repository>/tcl -f interface/stlink.cfg -f target/stm32l4x.cfg`.

### 3. Launch OpenOCD

Press **Launch OpenOCD**.

**What you should see:**

- the button changes to **Restart OpenOCD** and a red **Stop** button appears in the top bar;
- after about a second the dot next to **Tcl 127.0.0.1:6666** lights up, and a green line *Connected.*
  appears (the Studio connects by itself; this is the checkbox *Automatically connect to the Tcl server
  after launch*);
- the **Overview** card now says *Ready*.

If OpenOCD stops, a red line *OpenOCD stopped: ...* shows its last error. Look it up in
[Troubleshooting](studio-troubleshooting.md).

### 4. Flash the program

1. Open **Flash**.
2. Press **Refresh banks**. You should see a table with the flash banks of the chip.
3. In *Program and verify*, press **Browse…** next to **Image file** and choose
   `examples/st/fw/build/nucleo-l476rg.elf`. A relative path starts in the repository root.
4. Leave **Verify and reset** ticked and press **Program helper**.

**What you should see:** the output panel lists the programming and verify messages of OpenOCD, and the
LED on the board starts to blink.

!!! note "Two ways to write"
    **Program helper** sends OpenOCD's `program` command: it resets and halts the chip, writes, verifies and resets again.
    **Write image** sends `flash write_image`; use it when the chip is already halted and you want the
    single steps. The panel above the buttons shows both commands before you press.

### 5. Halt, step, look

1. Open **Debug**.
2. Press **Reset halt**. The chip restarts and stops before its first instruction.
3. Press **Step** a few times, then **Disassemble PC** to see where you are.
4. Open **Registers** and press **Load registers**.
5. Press **Resume** on the **Debug** page to let the program run again.

**What you should see:** after **Reset halt** the LED stops blinking. Each step moves the `pc` value.

### 6. Source-level debugging with GDB

The Studio shows the machine level. For C source, connect GDB to the same OpenOCD (port 3333):

```bash
arm-none-eabi-gdb examples/st/fw/build/nucleo-l476rg.elf \
  -ex "target extended-remote :3333" -ex "monitor reset halt" -ex "break main" -ex continue
```

For VS Code, the **Projects** page writes a ready `launch.json`; see [Pages and files](studio-pages.md#projects).

### 7. Stop

Press **Stop** in the top bar. OpenOCD ends and the probe is free again.

## Other probes and chips

The steps are the same. These pages tell you which files to pick and what is special:

| Hardware | Page |
|---|---|
| STM32 Nucleo, several ST-LINKs at once | [STM32 Nucleo over ST-LINK](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/usage/stm32_nucleo_stlink.md) |
| TI C2000 with XDS100v2 / v3 | [C2000 support](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/targets/ti_c2000_support.md), [XDS100](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/usage/xds100.md) |
| TI MSPM0 with XDS110 | [MSPM0C1104](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/targets/ti_mspm0c1104.md), [XDS110](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/usage/xds110.md) |
| Microchip PICkit 2/3/4, ICD 4 | [PICkit and ICD](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/programmers/microchip_pickit_icd.md) |
| dsPIC | [dsPIC support](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/targets/microchip_dspic_support.md) |
| AVR8 | [AVR support](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/targets/microchip_avr_support.md) |
| Everything else | [Support matrix](reference-support-matrix.md) |

!!! warning "PIC and dsPIC probes"
    **Scan and identify chips** does not ask PICkit and ICD probes for the chip. Reading a PIC device ID
    needs programming mode, and that resets the chip. Pick the target by hand.

## Without the Studio

Everything above is plain OpenOCD underneath. The same session on the command line:

```bash
openocd -s tcl -f board/st_nucleo_l4.cfg \
  -c "program examples/st/fw/build/nucleo-l476rg.elf verify reset exit"
```

See [First session](usage-first-session.md) and the short configurations in the `examples/` folder.

## Inside embeddyn

In the embeddyn Lab the Studio is the **Debug probe** workspace. The Lab starts the Studio server and shows
the page in a frame; nothing in this guide changes.
