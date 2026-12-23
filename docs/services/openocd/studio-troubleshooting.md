# Troubleshooting a debug session

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openocd/docs/studio/troubleshooting.md. Do not edit here. -->
!!! info "This page belongs to OpenOCD and debug extensions"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/studio/troubleshooting.md`](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/studio/troubleshooting.md). To change it, change it there.


This page lists the messages you really meet when you start OpenOCD Studio, launch OpenOCD and talk to a
chip, with the fix for each. Problems while *building* OpenOCD are on
[Build troubleshooting](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/deployment/troubleshooting.md).

!!! tip "First look here"
    - In the Studio, open **Logs**. It holds the full OpenOCD output and every command that was sent.
      **Export** saves it to a file you can attach to a bug report.
    - When OpenOCD stops, **Session Setup** and **Overview** show its last `Error:` line in red.
    - To get more detail, add `-d3` to **Extra OpenOCD arguments** and launch again.

A quick test outside the Studio. It loads one configuration, talks to the probe and the chip, and exits.
Run it from the repository root and replace the file with the example for your probe (see the `examples/`
folder):

```bash
openocd -s tcl -f examples/stlink-stm32f4.cfg -c "init; shutdown"
```

## Starting the Studio

| Message | Cause | Fix |
|---|---|---|
| `Node.js 20+ not found - install it from https://nodejs.org and run ./starter.sh again` | Node.js is missing or older than 20. | Install Node.js 20 or newer. |
| `Electron is not installed (its postinstall did not run?). Try: cd node_modules/electron && node install.js` | The Electron download did not finish during `npm ci`. | Run the command from the message in `gui/`, or use `./starter.sh --browser`. |
| `OpenOCD Studio bridge could not listen on 127.0.0.1:4500: ...` | Another program (often a second Studio) uses the port. | Close it, or start with `OPENOCD_GUI_PORT=4501 ./starter.sh --browser`. |
| `server did not answer on port 4500` | The server did not come up in time. | Read the output above the message; run `./starter.sh --rebuild`. |
| `OpenOCD Studio: the page is not built here (run npm run build in gui/). The WebSocket bridge is running.` | You opened the server address, but the page was never built. | Run `npm run build` in `gui/`, or use `npm run dev` and open `http://127.0.0.1:5173`. |
| The desktop window does not open and `ELECTRON_RUN_AS_NODE` is set in your shell | That variable makes Electron behave like plain Node.js. | Start with `starter.sh` / `starter.bat` or `npm run electron`; they remove the variable. |

## The page cannot reach its server

| Message | Cause | Fix |
|---|---|---|
| `The page has lost its bridge to the OpenOCD Studio server; reload the page or check Settings.` | The server stopped, or the address is wrong. | Start the server again and reload. In **Settings** check **WebSocket bridge URL** (default `ws://127.0.0.1:4500`) and press **Reconnect bridge**. |
| `No connection to the OpenOCD Studio server.` | Same as above, shown on Session Setup. | Same. |
| `Could not connect to bridge at ws://...` or `Timed out connecting to ws://...` (in Logs, followed by `; retrying`) | The page tries an address where no server listens. | If you changed `OPENOCD_GUI_PORT`, put the same port in **Settings**, or open the page with `?ws=ws://127.0.0.1:<port>`. |
| The WebSocket closes with `Only loopback browser origins are allowed` | The page was opened from another computer or host name. | Open it as `http://127.0.0.1:<port>/` on the computer that runs the server. |
| The page stays empty inside another application's frame | Framing is refused by default. | Start the server with `OPENOCD_GUI_EMBED_ORIGINS` set to the origin of that application. |

## Launching OpenOCD

| Message | Cause | Fix |
|---|---|---|
| `Pick the debug interface (the probe) and the target (the chip).` | A field of the session is empty, so **Launch** is off. | Fill the named field, or press **Scan and identify chips**. |
| `Pick a board configuration.` / `Name at least one configuration file.` | The same, in *Board config* or *Custom scripts* mode. | Choose a board file, or type at least one `.cfg` path. |
| `Not in the catalog: it is passed to OpenOCD as typed` | The name you typed is not one of the scripts under `tcl/`. | Fine for your own file. If it is a typing mistake, pick a name from the list. |
| `Failed to start OpenOCD: ...` | The `openocd` program was not found or cannot run. | Put a full path in **OpenOCD executable**, or set `OPENOCD_BIN` before you start the Studio. |
| `An OpenOCD process is already running` | The Studio already started one. | Press **Stop**, or use **Restart OpenOCD**. |
| `Can't find interface/....cfg` (or `target/`, `board/`) | OpenOCD does not find the script. Often an older `openocd` without this fork's files. | Use the `openocd` built from this repository. Check *Catalog root* on Session Setup; it must be this repository's `tcl` folder. |
| `Error: Debug Adapter has to be specified` | The session has a target file but no interface file. | Choose a **Debug interface**, or a board file that contains one. |
| `Error: couldn't bind tcl to socket on port 6666: ...` (also `gdb`, `telnet`) | Another OpenOCD already uses the port. | Stop the other OpenOCD. For two at once give each its own ports, for example `-c "gdb port 3340" -c "tcl port 6667"` in **Extra OpenOCD arguments**, and set the Tcl port in **Settings**. |

## The probe

| Message | Cause | Fix |
|---|---|---|
| `No recognizable programming interface detected. Check USB power, drivers, and cable connections.` | The scan found no known probe on USB. | Try another cable (many are charge-only) and another port. On Linux check with `lsusb`. You can still pick the interface file by hand. |
| `Error: libusb_open() failed with LIBUSB_ERROR_ACCESS` | Linux: your user may not open the USB device. | Install the udev rules (below), then unplug and plug in the probe. |
| `Error: libusb_open() failed with LIBUSB_ERROR_NOT_SUPPORTED` | Windows: the probe has a driver that libusb cannot use. | Give the debug interface of the probe a WinUSB driver. See [Windows notes](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/getting_started/windows.md). |
| `Error: open failed` (ST-LINK) | No ST-LINK found, no permission, or another program holds it. | Close other debug tools (STM32CubeIDE, a second OpenOCD). Check the udev rules. |
| `Error: unable to open ftdi device with description '...', serial '...' at bus location '...'` | No FTDI probe with that name or serial. Boards with an on-board FT2232 often report another product name than the interface file expects. | Use the **Use ...** button of the detected probe; it adds `adapter serial` and the real product name. For XDS100 see [XDS100](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/usage/xds100.md). |
| `Error: unable to find a matching CMSIS-DAP device` | No CMSIS-DAP probe, or the wrong serial. | Check the cable; remove an old `adapter serial` from **Extra OpenOCD arguments**. |
| `OpenOCD is running: the probe it uses is busy and cannot be identified until it is stopped` | **Scan and identify chips** cannot ask a probe that is in use. | Press **Stop**, then scan again. |
| OpenOCD picks the wrong one of two equal probes | Probes of one kind share a USB ID. | Press **Use ... · SN ...** on the probe you want; it adds `-c "adapter serial <serial>"`. |

Linux udev rules, once per computer, from the repository root:

```bash
sudo cp contrib/99-openocd-probes.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
```

`contrib/99-openocd-xds100.rules` covers the TI XDS100 probes and `contrib/60-openocd.rules` is the long
upstream list.

## The chip does not answer

| Message | Cause | Fix |
|---|---|---|
| `No chip identified: ...` under a probe | The probe works but nothing answered on SWD or JTAG. | Check power, the debug cable and its direction, and that the chip is not held in reset. Open *OpenOCD output* under the message for details. |
| `Error: init mode failed (unable to connect to the target)` | ST-LINK reached no chip. The chip has no power, the firmware switched the debug pins off, or it sleeps. | Check power and wires. Try `-c "reset_config srst_only srst_nogate connect_assert_srst"` in **Extra OpenOCD arguments** to connect under reset. |
| `Error: target voltage may be too low for reliable debugging` | The probe measures a low supply on the target. | Power the board; check the VTref / 3V3 wire. |
| `Error: Error connecting DP: cannot read IDR` | SWD gets no answer. | Check SWDIO, SWCLK and ground. Lower the speed: `-c "adapter speed 100"`. |
| `Error: JTAG scan chain interrogation failed: all ones` (or `all zeroes`) | JTAG reads a stuck line: no power, wrong wiring, wrong boot mode, or the wrong transport. | Check TDO and power. Lower the adapter speed. For TI C2000 see [C2000 support](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/targets/ti_c2000_support.md). |
| `Automatic Tcl connection did not succeed; use Connect after OpenOCD is ready` | OpenOCD started slowly or stopped at once. | If OpenOCD still runs, press **Connect**. If it stopped, read its last error. |
| `Timed out connecting to OpenOCD at 127.0.0.1:6666` | No OpenOCD listens on the Tcl port. | Launch OpenOCD first. If the session uses `tcl port disabled` or another port, change it or set the port in **Settings**. |

## Commands fail after connecting

| Message | Cause | Fix |
|---|---|---|
| `Not connected to OpenOCD` | A button was used before the Tcl dot was lit. | Press **Connect** in the top bar. |
| Buttons on **Overview** and **Debug** are grey | Not connected, or the session has no CPU (an FPGA or CPLD). | Connect. For FPGA and CPLD use **Advanced** (PLD, SVF). |
| `Target not halted` (flash, register and step commands) | The command needs a stopped CPU. | Press **Halt** or **Reset halt** on the **Debug** page first. |
| **Refresh banks** on **Flash** shows nothing | The target file defines no flash bank, or flash is not set up yet. | Press **Flash init**, then **Refresh banks**. Some chips of this fork are programmed another way; see the page of your chip under *Targets* and *Programmers*. |
| The image file is "not found" although it exists | The path is read on the computer that runs the server, relative to the working folder. | Choose the file with **Browse…**; it gives a path the server can open. |
| `Bridge request timed out` | A long command (large flash write, slow probe) took longer than the timeout. | Raise **Command timeout (ms)** in **Settings**. The command may still finish; look in **Logs**. |
| The **Crash** page shows only where the core stopped | Cortex-M0, M0+ and M23 have no fault status registers. | Nothing to fix; use the stopped address and the saved registers. |

## Still stuck

1. Run the same command outside the Studio. Copy it from *Launch and connection* on **Session Setup** and
   add `-d3`.
2. Lower the speed (`-c "adapter speed 100"`) and try again.
3. Compare with a working example in the `examples/` folder for your probe.
4. Open an issue with the exported log, the probe, the chip and the exact command.

## Inside embeddyn

In the embeddyn Lab the Studio runs in the **Debug probe** workspace and the Lab starts its server. When the
frame stays empty, press **Start** there; the messages above then apply unchanged.
