# Debug emulated firmware with cortex-debug

!!! tip
    For a processor **inside an FPGA** (a RISC-V in the FPGA design), see [FPGA debug](../lab/fpga-debug.md).

Every dev board in the Lab can be debugged at source level — breakpoints, stepping, variables, registers,
peripheral view — with the [cortex-debug](https://github.com/Marus/cortex-debug) VS Code extension (or a
fork of it; the configuration is identical). No OpenOCD, no probe, no hardware: Renode has a GDB server
built in, and the emulated CPU is the target.

```
VS Code + cortex-debug ──> arm-none-eabi-gdb ──TCP :3333──> Renode GDB stub ──> emulated Cortex-M
```

## How it fits together

* Renode's Monitor command `machine StartGdbServer <port>` starts a GDB remote stub inside the emulation.
* cortex-debug is told the server already exists (`servertype: "external"`) and simply points its
  `arm-none-eabi-gdb` at the TCP port.
* The emulation **does not start until the debugger connects**, so the CPU is still sitting at the reset
  vector — you never miss boot code, and every breakpoint can be planted before anything runs.
* Renode controls execution itself, so breakpoints are unlimited (no flash-patch hardware unit), single
  steps are exact, and virtual time only advances while the CPU runs — stopping at a breakpoint freezes
  the timers and the UART exactly where they were.

!!! tip "A firmware project of your own"
    `python -m embeddyn.mechatronics.devboards setup <board> <project> --elf build/app.elf [--pinout x.zpinproj]`
    sets up a whole project at once: `debug.sh`, `gdb.sh`, VS Code tasks that start and stop Renode around the
    session, the cortex-debug configuration and a Lab project. See
    [tutorial 13](../tutorials/mspm0c1104-pinout-debug.md).

## Step 1 — generate the VS Code configuration

```bash
python -m embeddyn.mechatronics.devboards debug lp_mspm0c1104 --write-vscode
```

This adds (or updates) an entry in `.vscode/launch.json`:

```json
{
    "name": "LP-MSPM0C1104 LaunchPad (Renode)",
    "type": "cortex-debug",
    "request": "launch",
    "overrideLaunchCommands": ["monitor reset init", "maintenance flush register-cache"],
    "overrideResetCommands": ["monitor reset init", "maintenance flush register-cache"],
    "servertype": "external",
    "gdbTarget": "localhost:3333",
    "executable": "${workspaceFolder}/examples/mechatronics/firmware/devboards/bin/lp_mspm0c1104.elf",
    "runToEntryPoint": "main",
    "showDevDebugOutput": "off",
    "gdbPath": "C:/arm-none-eabi/11_3/bin/arm-none-eabi-gdb.exe"
}
```

The fields that matter:

| Field | Why |
|---|---|
| `request: launch` | cortex-debug honours `runToEntryPoint` only for `launch`; with `attach` you stop in the reset handler |
| `overrideLaunchCommands` | replaces cortex-debug's flashing (`load`): Renode already holds the ELF, so the board is only reset. Renode's GDB server knows `reset init`, not `reset halt`; the flush makes GDB read the registers again |
| `overrideResetCommands` | the same for the Reset button |
| `servertype: external` | cortex-debug must not start OpenOCD/pyOCD; Renode is the server |
| `gdbTarget` | where Renode's GDB stub listens (`--port` changes it) |
| `runToEntryPoint` | on connect, continue straight to `main` — drop it to stop at the reset handler instead |
| `gdbPath` | your `arm-none-eabi-gdb`; auto-detected, or set `armToolchainPath` in VS Code instead |

Useful options:

```bash
# debug your own firmware instead of the demo
python -m embeddyn.mechatronics.devboards debug lp_mspm0c1104 --firmware path/to/your.elf --write-vscode

# peripheral registers in the debug sidebar, from a CMSIS-SVD file
python -m embeddyn.mechatronics.devboards debug lp_mspm0c1104 --svd path/to/mspm0c110x.svd --write-vscode

# several boards at once need distinct ports
python -m embeddyn.mechatronics.devboards debug lp_mspm0c1104 --port 3334 --write-vscode
```

## Step 2 — start Renode

Either let the helper launch it:

```bash
python -m embeddyn.mechatronics.devboards debug lp_mspm0c1104 --run
```

or copy the command line it prints — it is the board's normal boot script plus the GDB server:

```
renode --disable-gui --console --plain -e '$bin=@<firmware>.elf; include @<board>.resc; macro reset "sysbus LoadELF $bin"; logLevel 1; machine StartGdbServer 3333; logLevel 3'
```

The `reset` macro loads the program again whenever the machine is reset; without it a reset leaves the CPU at address 0.
The `logLevel` pair lets the "GDB server ... started" line through, which the VS Code task waits for.

Renode sits idle in the Monitor console, waiting. (Use the Renode build of the embeddyn fork — see
[Build Renode with custom cores](build-renode.md); upstream Renode does not have the MSPM0 models.)

## Step 3 — debug in VS Code

Open the firmware folder, press **F5** and pick the configuration. cortex-debug connects, the emulation
starts, runs to `main` and halts. From there everything works as on real hardware:

* breakpoints, conditional breakpoints, single step, step into/out, instruction stepping in disassembly;
* variables, watches, the call stack, memory view;
* the peripheral register view when an SVD file is configured;
* the Renode Monitor itself through gdb: in the **Debug Console** type

  ```
  -exec monitor sysbus ReadWord 0x20000000
  -exec monitor iomux PinLevel 22
  -exec monitor cpu PC
  ```

  any [Renode Monitor command](https://renode.readthedocs.io/) works this way, which is something no
  real probe can do.

## Working notes

* **Rebuilds:** every session start and reset loads the ELF again, so after rebuilding, stop the session and
  press F5; Renode can keep running. Rebuilding with `-g` is required for source lines — the demo firmware already
  is. `-Os` inlines aggressively; for a comfortable debugging session build your own firmware with `-O0`
  or `-O1`.
* **Live variables:** the GDB stub only answers while the CPU is stopped, so cortex-debug's continuous
  refresh looks frozen during a run. That is normal; everything updates on the next halt.
* **UART output** still goes where the board sends it — run Renode with its console visible, or add
  `uart0 CreateFileBackend @/path/console.txt true` to the `-e` commands before `StartGdbServer`.
* **Two boards at once** work the same as two real ones: separate Renode processes, separate ports
  (`--port 3333` / `--port 3334`), separate VS Code debug sessions.

## Inside the Lab co-simulation

The session above is the board running standalone. To debug firmware *while the Lab drives its pins* —
the button switch pressing in real time, the plant feeding the ADC — start Renode yourself with **both**
servers, the GDB stub and the External Control server the adapter uses:

```
renode --disable-gui --console --plain -e '$bin=@<firmware>.elf; include @<board>.resc;
    machine StartGdbServer 3333; emulation CreateExternalControlServer "embeddyn" <port>'
```

then set `launch: false` and the matching `port` in the board instance's options in the Lab project
(see [the Renode reference](../reference/renode.md)). The Lab connects to the running instance and
advances virtual time with `RunFor`, while you debug over GDB. Be aware the two interact: the CPU only
moves when the co-simulation runs it, so breakpoints halt the co-simulation's notion of progress too —
which is exactly what you want when inspecting a control loop.

## Boards without an ELF

The C2000 and ESP32 boards load another kind of image and need their own GDB. They get an `attach` configuration
without the reset: the session stops at the reset vector, and starting over means restarting Renode.

## If the connection fails

| Symptom | Cause |
|---|---|
| `Connection refused` on port 3333 | Renode is not running, or the `.resc` failed — read the Monitor console; with upstream Renode the MSPM0 platform types are unknown |
| gdb connects but the CPU is running free | another gdb client already connected; the server starts the emulation on the first connection |
| Stops in the reset handler, not in `main` | an older configuration with `request: attach`: run `devboards setup` or `debug --write-vscode` again |
| No source lines, only disassembly | firmware built without `-g`, or `executable` in launch.json points at a different ELF than the one Renode loaded |
| `monitor` commands error | typo — they go to the Renode Monitor verbatim; try them in Renode's own console first |
