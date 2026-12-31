# Hardware at another computer

Your boards and instruments are plugged into a computer in the workshop, and you sit somewhere else in the same private
network (Tailscale, WireGuard, OpenVPN, ZeroTier…). The Lab uses them from here: in runs, for debugging and flashing, and for
measuring with the test bench. The other computer is called a **station**.

| | |
|---|---|
| **Open it** | **Station ▾** in the toolbar, or [Hardware](hardware.md), the choice of computer at the top left |
| **Needs there** | Linux, Windows or macOS; SSH with a key and Python 3, or a running station (`embeddyn station serve`) |
| **Works with** | serial ports, debug probes, FPGA boards, CAN adapters, instruments in the network there, the test bench, whole USB devices |

!!! danger "You may not see it move"
    A run or a new firmware moves a machine that is somewhere else. Somebody has to be there, or nothing may be able to
    happen. The emergency stop belongs into the wiring there.

![A board at another computer in a run, with a debug port open](../images/lab/hardware-station.png)

## The Station menu

![The Station menu while this computer is shared](../images/lab/station-menu.png)

**Station ▾** in the toolbar is there in every workspace. A green dot says that this computer is shared.

| Entry | What it does |
|---|---|
| **Share this computer…** | does what `embeddyn station serve` does, without a terminal: see [Share this computer](#share-this-computer) |
| **Copy the pairing line** | for the other computer. It holds the key |
| **Users, log and key…** | who uses what here, what happened (also who was refused), a new key |
| **Stop sharing** | whoever uses something here loses it now |
| the name of a computer | opens **Hardware** with the devices of that computer |
| **Another computer…** | connects one: see below |

## Connect

Choose **Station ▾ › Another computer…**, or press **＋ Another computer…** in **Hardware**, and choose one of two ways.

**With SSH.** Write `user@computer`. The Lab starts a small program there through SSH and ends it with itself. Nothing is
installed, and no port is opened. Log in there once in a terminal before, so that your computer knows its key, and set up a
login by key (`ssh-copy-id`): the Lab cannot type a password.

**Without SSH.** Run this at the other computer, or choose **Station ▾ › Share this computer…** in its Lab:

```bash
embeddyn station serve
```

It shows a line that begins with `embeddyn-station:`. Paste it here. The station listens only on the addresses of the VPN. Is
there none, it does not start; `--listen ADDRESS` names one.

### Share this computer

The window has the options of the command, and keeps them for the next time:

| In the window | In the command | |
|---|---|---|
| **Listens on** | `--listen` | the addresses of your VPN are found and ticked. *Another address* is for a private network that is not found |
| **Port** | `--port` | 48620 |
| **Instruments in the network here** | `--share` | a name, and the address with its port |
| **New key** | `--new-key` | the old line stops working |

Sharing ends when the Lab ends or restarts. For a computer that has to be a station all the time, run the command there instead. Only one
of them can have the port.

### If one of them runs Windows

Both can: the computer with the boards and the one with the Lab.

- **SSH to a Windows computer** needs its *OpenSSH Server* (Settings, Optional features). The Lab finds Python as `python3`, `python` or
  `py`, and brings what it needs for serial ports along. For an administrator the key belongs into
  `C:\ProgramData\ssh\administrators_authorized_keys`, not into the folder of the user.
- **Without SSH** the firewall of Windows refuses the other computers at first. The station shows the one command that lets the VPN in.
  Run it once in PowerShell as administrator.
- **Serial ports** are called `COM3`: `station://workshop/COM3`. The serial number, `usb:066AFF53`, stays the same in every socket.
- **CAN adapters** work there through the driver of their maker and python-can (PCAN, Kvaser, Vector, IXXAT, gs_usb), so that computer
  needs embeddyn or python-can. One program at a time has such an adapter. *Bitrate* in the Lab sets its speed; on Linux the station's
  computer has set it.

## What you can do with a device there

| Button | For |
|---|---|
| **Listen**, **Use as a board**, **Use as a serial line**, **Use the chip**, **Use as a CAN bus** | the same as with a device that is plugged in here: see [Real hardware](hardware.md) |
| **For other programs** | an address such as `rfc2217://127.0.0.1:40123` for esptool, PlatformIO and other programs that use pyserial; with speed, DTR and RTS, so that they can restart an ESP32 |
| **Debug…** | a GDB port here. OpenOCD runs there |
| **Flash…** | an `.elf`, `.hex` or `.bin` file into the chip on a debug probe, checked after writing |
| **Flash an FPGA…** | a bitstream into an FPGA board, with openFPGALoader there |
| **Whole USB device…** | the device as if it were plugged in here, for the programs of its maker |

One device has one user at a time; the page says who. A CAN bus can have several.

Everywhere in the Lab an address can be one of a station: `station://workshop/usb:066AFF53`, `station://workshop//dev/ttyUSB0`,
`station://workshop/can0`. So a project keeps working when the board moves to another computer: change the address.

### Put a program on an ESP8266 there

The ESP8266 is programmed over its serial port. A NodeMCU or D1 mini has the USB-to-serial chip for that on the board.

1. In **Hardware** choose the computer, and press **For other programs** at the board's serial port. It shows an address, such as
   `rfc2217://127.0.0.1:40123`. Without the Lab, this prints it and keeps the way open until you press Ctrl+C:

    ```bash
    embeddyn station forward station://workshop//dev/ttyUSB0
    ```

2. Install esptool on this computer, once:

    ```bash
    python -m pip install esptool
    ```

3. Ask the chip who it is. This writes nothing:

    ```bash
    python -m esptool --chip esp8266 --port rfc2217://127.0.0.1:40123 flash_id
    ```

4. Write the program. The `.bin` files of the examples hold the whole flash, so they belong at address 0:

    ```bash
    python -m esptool --chip esp8266 --port rfc2217://127.0.0.1:40123 --baud 115200 write_flash 0x0 esp8266_node.bin
    ```

esptool restarts the chip into its loader with DTR and RTS, which the station passes on. If it says *Failed to connect*, the way over the
network was too slow for that, or the board does not have these two lines: somebody there holds **FLASH** (GPIO0 to GND), presses **RST**, lets go
of **FLASH**, and you start the command again with `--before no_reset`.

An Arduino sketch or a program of the ESP8266 SDK goes the same way: give this address as the port to esptool.

### Put a program on an nRF52840 SuperMini there

There are two ways. The first one needs no extra hardware, but a hand there.

**Over USB, with a `.uf2` file.** The board's own loader shows a small drive.

1. Somebody there connects **RST** to **GND** twice, quickly. The board then shows itself as a USB drive, often named `NICENANO`.
2. Copy the `.uf2` file to that drive, there:

    ```bash
    scp range_beacon.uf2 me@workshop-pi:/media/me/NICENANO/
    ```

   Or take the drive to this computer: **Whole USB device… › Plug it in here**, then copy the file as to any USB stick.
3. The drive disappears, and the program runs. An error about the drive at that moment is normal.

Look into `INFO_UF2.TXT` on the drive first. The examples' `.uf2` files start at 0x26000, the place behind **SoftDevice S140 6.1.1**. If the file names
version 7, the place is 0x27000, and the program has to be built with that number (see `build.sh`).

**With a debug probe on SWDIO, SWCLK, GND and 3.3 V.** Then nobody has to be there. In **Hardware**, press **Flash…** at the probe, or:

```bash
embeddyn station flash station://workshop/any range_beacon.elf --chip target/nrf52.cfg
```

The `.elf` files of the examples start at address 0: they **replace the USB loader**. To use `.uf2` files again later, the loader has to be written back with the probe.

!!! warning "Not tried on real boards yet"
    The files and commands come from the formats and from how the station passes a serial port on. The `.uf2` variant ran in the emulator only.

### The test bench there

In [Bench](bench.md) choose the computer behind **at**, then press **Start**. Its instruments and cameras are used, and its
measurements go into the Runs of this computer. That computer needs embeddyn. With SSH, name the Python that has it, under *another
Python there*.

### Instruments in the network there

An oscilloscope that only the other computer can reach is shared by name, in the window **Share this computer** there or with:

```bash
embeddyn station serve --share scope=192.168.5.20:5025
```

Nothing else in that network can be reached through the station.

### Whole USB devices

**Whole USB device… › Plug it in here** makes a device of the other computer a USB device of this one, for the programs of its maker.
The Lab does all of it:

1. The station shares this one device. A window on that computer asks for the administrator's permission, so somebody has to be there and
   agree. The first time this also installs what is missing: [usbipd-win](https://github.com/dorssel/usbipd-win) on Windows, the package
   `usbip` or `linux-tools` on Linux.
2. This computer asks for your password and plugs the device in.

A board that restarts into its bootloader is unplugged and plugged in again, as USB sees it. The Lab fetches it again each time. **Give back**
in the list of the Hardware workspace returns the device; closing the Lab does so too.

- **Old station:** a computer with an embeddyn from before 31 December 2026 has to be updated first.
- **A Lab on Windows** needs a USB/IP client with a driver, such as [usbip-win2](https://github.com/vadimgrn/usbip-win2). The Lab does not
  install it, and shows the commands for that side.
- **A Linux station without a desktop** cannot ask for a password. It shares devices only if its user is root or may use `sudo` without a
  password. Otherwise the window shows the commands under **Do it by hand**.
- **Safety:** USB/IP itself knows no password. When the Lab installs usbipd-win, it switches off the firewall rule that would open TCP port
  3240 to the network, because the station needs it on its own computer alone. If you use usbipd-win from WSL, switch the rule `usbipd` on
  again. On Linux, let the firewall refuse port 3240.

## When the network fails

For a **Real board** the station keeps the safe values. If the connection ends, or nothing comes for as long as *silent* says (1 s),
it sends them to the board and lets go of it. The run ends, or goes on with the last numbers, as you chose.

!!! warning "Update embeddyn on a Windows computer that is a station"
    Up to 29 December 2026 a station on Windows did not send the safe values when the other computer only fell silent, for example when
    it was suspended or its network was cut. It sent them only when the connection was closed. Update embeddyn there and start the station again.

A **Real microcontroller**, a **serial line** and a **CAN bus** have no such net: what was written last stays. Give such firmware a time
limit of its own.

A VPN also adds time. What *there and back* says has to be much shorter than what your control needs, else the control belongs on the
board. Over a relay it can be 100 ms and more.

## Who may use it

Both sides prove that they know the key, without sending it. The bytes themselves are protected by the VPN or SSH, not by the
station. Whoever has the key can flash and debug, and OpenOCD can run programs: **give it only to somebody whom you would give a login.**
The keys are in `stations.json` and `station.key` in embeddyn's data folder, readable for you alone. `embeddyn station serve --new-key`, or **New key** in the Lab,
makes the old line worthless.

## From the command line

```bash
embeddyn station add workshop me@workshop-pi
```

```bash
embeddyn station devices workshop
```

```bash
embeddyn station forward station://workshop/usb:0001
```

```bash
embeddyn station flash station://workshop/066AFF53 build/firmware.elf --chip STM32L476RG
```

`any` in the place of the probe's serial number takes the only one. For chips that are no STM32 name OpenOCD's file:
`--chip target/rp2040.cfg`.

## How it was tested

On one computer, between two processes: a board on a pseudo terminal, a CAN bus made of a socket pair, an OpenOCD stand-in, an `ssh`
stand-in that starts the real program with the system's Python, and the real test bench without instruments. **Not tried yet:** a second
computer over a real VPN, a real SSH server, real probes and FPGA boards, and USB/IP with the kernel.

**Windows and macOS** have been written for and tried only in part on Linux: with made-up answers of Windows and pretending to be it. The same tests
are ready to run on Windows, where one of them asks Windows itself for its USB devices, serial ports and addresses.
