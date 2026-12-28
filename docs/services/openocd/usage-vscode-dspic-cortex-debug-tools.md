# dsPIC in VS Code: Cortex-Debug and Its Companion Views

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openocd/docs/usage/vscode_dspic_cortex_debug_tools.md. Do not edit here. -->
!!! info "This page belongs to OpenOCD and debug extensions"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/usage/vscode_dspic_cortex_debug_tools.md`](https://github.com/xsession/openocd/blob/891a20184a8e47a1ad540613346fb3e5d000d94d/docs/usage/vscode_dspic_cortex_debug_tools.md). To change it, change it there.


This page walks through a dsPIC30F debug session in VS Code. It uses
Cortex-Debug and the four extensions it depends on. The target is the Renode
dsPIC30F5011 model running a small demo firmware. The same launch settings, with
`servertype: "openocd"` and the PICkit 4 configuration, drive a real chip
through OpenOCD (see [dsPIC30F debugging](https://github.com/xsession/openocd/blob/891a20184a8e47a1ad540613346fb3e5d000d94d/docs/development/dspic30_debug.md)).

Checked on 2026-12-08 with VS Code 1.147, the xsession builds of the
extensions below, `pic30-elf-gdb` from embeddyn `tools/gdb-dspic`, and the
Renode `merge-renode-1.17.1` build.

## The extensions

| Extension | ID | What it adds |
| --- | --- | --- |
| Cortex-Debug | `xsession.cortex-debug` | The debug adapter: launch, breakpoints, stepping, variables, registers, disassembly. `"targetCore": "dspic"` switches off the Cortex-M-only features. |
| Debug Tracker | `xsession.debug-tracker-vscode` | Tells the other three views when a session starts, stops and continues. |
| Peripheral Viewer | `xsession.peripheral-viewer` | The **XPeripherals** tree, read from an SVD file. |
| Memory View | `xsession.memory-view` | The **MEMORY** panel: a hex dump that follows the session. |
| RTOS Views | `xsession.rtos-views` | The **xRTOS** panel: tasks of a detected RTOS. |

Cortex-Debug lists the other four as `extensionDependencies`, so VS Code
installs or enables them together. The sources are the submodules in
`externals/`. To try unpackaged builds without touching your normal VS Code
profile, start a separate instance with its own profile:

```bash
code --user-data-dir /tmp/vsc-user --extensions-dir /tmp/vsc-ext \
  --extensionDevelopmentPath=externals/cortex-debug \
  --extensionDevelopmentPath=externals/debug-tracker-vscode \
  --extensionDevelopmentPath=externals/peripheral-viewer \
  --extensionDevelopmentPath=externals/memview \
  --extensionDevelopmentPath=externals/rtos-views \
  path/to/workspace
```

Each extension must be built first (`npm install`, then `npm run compile`,
or `npm run build` where the package uses that name).

## The emulated target

The demo firmware has:

- a Timer1 interrupt that counts ticks;
- a three-state machine that takes eight samples into a struct;
- a toggle of RD0;
- a UART1 line on each report.

Build it with XC16 and the device linker script. Build it in the workspace
folder, so the source paths in the DWARF data point at the file VS Code has
open:

```bash
xc16-gcc -mcpu=30F5011 -g -O0 -omf=elf -o demo.elf demo.c \
  -Wl,--script=<xc16>/support/dsPIC30F/gld/p30F5011.gld,--heap=0
xc16-bin2hex -omf=elf demo.elf
python3 <renode>/tools/dspic30/hex2prog.py demo.hex img
```

`hex2prog.py` writes one binary per memory region and prints the Renode
commands that load them. The Renode script loads the CPU platform, then the
images, then starts a GDB server:

```text
using sysbus
mach create "dspic30f5011-demo"
machine LoadPlatformDescription @platforms/cpus/microchip/dspic30f5011.repl
sysbus LoadBinary @img/demo_000000.bin 0x1000000
sysbus LoadBinary @img/demo_f80000.bin 0x2f00000
showAnalyzer sysbus.uart1
machine StartGdbServer 3335
```

Run Renode with a telnet monitor (`renode --disable-xwt --port 12399 -e
"include @demo.resc"`). With `--console`, Renode exits when standard input
closes. `sysbus LoadSymbolsFrom` does not accept XC16 ELF files yet (it
fails on a section index of 0xFF00), so leave it out.

## Launch configuration

```json
{
  "name": "dsPIC30F5011 (Renode)",
  "type": "cortex-debug",
  "request": "launch",
  "servertype": "external",
  "gdbTarget": "localhost:3335",
  "targetCore": "dspic",
  "cwd": "${workspaceFolder}",
  "executable": "${workspaceFolder}/demo.elf",
  "armToolchainPath": "/path/to/gdb-dspic/bin",
  "svdFile": "svd/microchip/dspic30f5011.svd",
  "overrideLaunchCommands": ["monitor machine Reset"],
  "runToEntryPoint": "main"
}
```

- `overrideLaunchCommands` resets the emulated machine through the Renode
  monitor instead of loading the ELF. Renode already holds the images.
- Leave out `liveWatch`. Live watch opens a second GDB connection, and the
  Renode GDB server accepts one client per port. Enabling it left the main
  session stuck on the "cortex-debug-dummy" entry frame and the GDB server
  in a bad state until Renode restarted.

## Walkthrough

### Run to `main`

F5 resets the machine and stops at the first line of `main`. Call Stack,
Breakpoints and the XPeripherals tree are filled in from the start.

![Session stopped at main](assets/docs-usage-images-dspic-vscode-run-to-main.png)

### Breakpoint in an interrupt handler

A breakpoint inside `_T1Interrupt` stops with the handler's source line.
The call stack continues into the code the interrupt broke into, here
`uart_puts` called from `main`.

![Breakpoint inside the Timer1 handler](assets/docs-usage-images-dspic-vscode-isr-breakpoint.png)

### Watch and structures

Watch expressions take any C expression GDB accepts. `demo` expands into its
enum, integer and array members. Locals show the `d` pointer with its symbol.

![Watch view with the demo structure](assets/docs-usage-images-dspic-vscode-watch-struct.png)

### Registers and disassembly

The Registers scope lists W0–W15, SR, CORCON and the other core registers.
**Open Disassembly View** shows 24-bit instructions at
`0x01000000 + 2 * PC`, mixed with source lines.

![Registers and the disassembly view](assets/docs-usage-images-dspic-vscode-disassembly-registers.png)

### Memory view

**Add new memory view (for debugger)** opens a hex dump at an address or
expression. At `0x0800` the first words are `demo`: state 2 (REPORT), ticks
9, then the samples 0x6f, 0x94, 0xb9 and so on.

![Memory view of RAM](assets/docs-usage-images-dspic-vscode-memory-view.png)

### Peripherals

XPeripherals reads the SVD file and shows every SFR with its fields. The
core registers at 0x0000–0x0053 come first. W0 = 0x0002, W1 = 0x000a and
W2 = 0x0802 match the Registers scope. The bus peripherals follow, for
example U1MODE = 0x8000 and U1BRG = 0x000b from the demo's UART set-up.

![Peripheral viewer with the core SFRs](assets/docs-usage-images-dspic-vscode-peripherals.png)

### RTOS views

The demo has no RTOS, and the panel says so. Before 2026-12-08, the panel
reported "FreeRTOS detected" on any target without an RTOS. Cortex-Debug
answers a hover evaluation of a missing symbol with the text `<error>`
instead of a failure, and RTOS Views took that text as a value. RTOS Views
now treats it as "symbol not found".

![RTOS views on a target without an RTOS](assets/docs-usage-images-dspic-vscode-rtos-views.png)

## Fixes this walkthrough needed

| Where | Problem | Fix |
| --- | --- | --- |
| `pic30-elf-gdb` (embeddyn binutils-gdb patch 0006) | XC16 compile units give `DW_AT_low_pc`/`DW_AT_high_pc` for `.text` only. Interrupt handlers live in another section, so a stop inside them had no source line. | For pic30 objects, the subprograms add their own ranges to the unit. |
| `pic30-elf-gdb` (patch 0003) | The unwinder stopped at `push RCOUNT` in an interrupt prologue and reported a bogus caller. | It accepts `PUSH f`, `POP f` and `RETFIE`. |
| Renode GDB server | Memory reads went to the system bus only. The dsPIC core registers mapped at 0x0000–0x0053 and the PSV window at 0x8000 are inside the CPU, so the peripheral viewer failed on the SFR block and `const char *` strings did not display. | The CPU can serve such addresses through `IGdbMemoryView`. The dsPIC model answers for its core registers and for PSV reads. |
| RTOS Views | False "FreeRTOS detected". | `<error>` evaluation results count as missing symbols. |
| dsPIC SVD files | The old generator read the addresses 0x3E8, 0x3F2, 0x44C and 0x456 as binary, so CAN registers such as `C2RXM0EIDH` landed on 0x000A in place of WREG5. Registers were missing, and most registers had only one field. | `tools/svd/dspic_edc_registers.py` rebuilds the register list from the EDC file. |

## Known gaps

- Live watch needs a second GDB client, which the Renode GDB server does not
  accept.
