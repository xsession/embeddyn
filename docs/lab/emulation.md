# Emulation

Start a firmware alone in Renode (or OpenOCD, or a native program), talk to it in a console, and stop it.

| | |
|---|---|
| **Open it** | the play button of the activity bar, or **Alt+5** |
| **Needs** | Renode for emulated chips, OpenOCD for real ones. The cards at the top say which are found |
| **Works on** | stored assets: firmware (`.elf`, `.out`, `.hex`, `.bin`), a platform (`.repl`), a script (`.resc`, `.cfg`). Sessions, their logs and telemetry are kept in the Studio data folder |

![The Emulation tab: tools found, and the form that starts a session](../images/lab-emulation.png)

## When to use it

- You want to know if a firmware boots at all, before you build a whole project around it.
- You want a Renode monitor line: pause, reset, read the program counter, list the peripherals.
- You want a session for the [Monitor](monitor.md) to plot, or a GDB port to connect a debugger to.

This workspace runs the firmware *alone*. To run it together with motors, circuits and sensors, put it on the
schematic in [Design](design.md) (a dev board, or **＋ Add component…**, **Emulation**).

## Your first five minutes

1. Press **Alt+5**. The cards at the top show each tool as **ready** or **missing**. If Renode is missing, set its
   path in [Settings](settings.md) under Tools.
2. Under **Add files** choose two files of the repository:
   `examples/mechatronics/firmware/rc-servo-l476.elf` and `examples/mechatronics/renode/stm32l476-servo.repl`.
   Each is stored and chosen in the list it belongs to: **Firmware** and **Platform .repl**.
3. Leave **Engine** on Renode and press **Start**. A row appears under **Sessions** with the status and the
   command that was run.
4. Press **Console** in that row. You see Renode's output as it comes.
5. Press **Pause**, then **Where is it?**: the console prints the program counter. Press **Peripherals** for the
   list of what the platform has. Press **Run** to go on.
6. Type a monitor command of your own in the line below and press Enter. The arrow keys bring earlier ones back.
7. Press **Stop** in the session's row when you are done.

## What is on the screen

| Control | What it does |
|---|---|
| Tool cards | every engine the Lab looked for: **ready** with its path, or **missing** |
| **Engine** | Renode, OpenOCD or Native executable |
| **Firmware**, **Platform .repl**, **Script .resc/.cfg** | the stored files of the session. Renode needs a script or a platform; OpenOCD needs a script |
| **Load address** | for a raw `.bin` in Renode, e.g. `0x08000000`. ELF and HEX files carry their addresses |
| **GDB port** | Renode opens a GDB server there: `target remote :3333` |
| **Extra arguments** | passed to the engine as they are |
| **Add files** | stores files on this computer and chooses each in its list |
| **Start** | starts the session |
| **Sessions** table | status, target, start time, command; **Console** and **Stop** per row |
| Console buttons | **Run**, **Pause**, **Reset**, **Where is it?**, **Peripherals**, **Close**. Each types the Renode command its tooltip names |

**Reset** loads the firmware again, because Renode empties the memory at a machine reset. OpenOCD does not read
this console: use the [Debug probe](probe.md) workspace for it.

## A console session, with pictures

![Opening the console, pausing, asking for the program counter and the peripherals](../images/lab/emulation-console.gif)

The buttons type Renode commands for you, so the console also teaches them: **Where is it?** is `sysbus.cpu PC`,
**Peripherals** is `peripherals`. A few more that are worth knowing:

| Command | What it answers |
|---|---|
| `machine GetTimeSourceInfo` | how much virtual time has passed, and how fast the emulation runs |
| `sysbus ReadDoubleWord 0x20000000` | a word of memory |
| `logLevel 0` | everything Renode can say; `logLevel 1` goes back |
| `sysbus LogPeripheralAccess sysbus.usart2` | each access to a peripheral, with its register |
| `runMacro $reset` | what the button **Reset** does |

If the console says `Address already in use`, another session still holds the **GDB port**: stop it in the table,
or give this one another port.

## How it connects to the rest

- [Monitor](monitor.md) plots the session's telemetry and watches its variables. [Logs](logs.md) filters its output
  and explains a crash.
- The firmware assets are the same as in [Firmware RE](firmware.md).
- The state of the tools also shows in the status bar, and their paths are set in [Settings](settings.md).
- A whole product, with physics around the firmware, is a project in [Design](design.md).

## Go deeper

- Reference: [session console](../reference/lab.md#session-console) and
  [Renode emulations of your own](../reference/lab.md#renode-emulations-of-your-own) (the schematic part).
- [Renode firmware-in-the-loop](../reference/renode.md) and [OpenOCD](../tools/openocd.md).
- [Local Studio user guide](../user/STUDIO.md#emulation-sessions): what a session records.
- [Lecture 5: firmware in the loop](../lectures/05-firmware-in-the-loop/index.md) and the guide
  [Emulate a real product](../guides/emulate-a-product.md).
