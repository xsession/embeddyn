---
name: add-target
description: Add a new MCU, FPGA, SoC or SOM (system-on-module) to embeddyn - from the part number to a chip that the Lab, the board tools, the debugger and the tests know. Use for "support <part number>", "add this processor/FPGA/module", or to finish a chip file that is marked UNFINISHED. It says which path to take and where every piece goes; the per-phase skills do the deep work.
version: 1.1.0
platforms: [linux]
metadata:
  hermes:
    tags: [embedded, renode, mcu, fpga, soc, som, emulation]
    category: embedded-emulation
    requires_toolsets: [terminal]
---

# A new target in embeddyn: MCU, FPGA, SoC or SOM

A target is supported when a program or bitstream for it runs in emulation and every place in embeddyn that offers chips offers
it: the chip list, the board tools, the Lab, the debugger, and a test that fails when it breaks. This skill is the map. The deep work
of each phase is in the skills it names; follow them, and do not mark a step done without its check.

Two trees are involved. Paths below start with **R/** for the Renode tree you build (`renode-merge/renode`, whose
`src/Infrastructure` is its own repository) and **E/** for embeddyn. embeddyn reads the chips live from Renode's `platforms/`;
there is no chip catalogue to regenerate.

Three commands do the mechanical part of an MCU:

| Command | Does |
|---|---|
| `embeddyn mechatronics target find PART` | chip file (one whose name starts the part number, or the nearest relative), the relatives with the longest name in common (nearest number first), UNFINISHED files, the agent profile, the FPGA table |
| `embeddyn mechatronics target new PART --like RELATIVE [--flash 512K] [--ram 0x18000] [--vendor v] [--copy]` | `R/platforms/cpus/<vendor>/<part>.repl` that `using`s the relative (or copies it, `--copy`) with the memory sizes changed and `// UNFINISHED` as its first line; the relative's profile copied with the chip's name changed where it is the chip's (`-DSTM32L476xx`, `stm32l476.repl`, not `NUCLEO-L476RG`) |
| `embeddyn mechatronics target check cpus/<vendor>/<part> [--finish]` | loads the file in Renode; on a Cortex-M chip with a UART it knows (PL011, 16550, STM32 USARTs, LPUART, LPC8xx, K6x, eUSCI, nRF UARTE, MSPM0, XMC, MAX326xx) it builds and runs a program that writes OK through the first one; `--finish` then takes the UNFINISHED line away and the mark from the profile |

`target check` needs `ARM_GCC` (an arm-none-eabi-gcc with its assembler and linker) and `RENODE_BIN`. Other cores and UARTs get a
load-only check; give those a `T` entry in `uart.py` (step 4 below). Of the tree's 104 Cortex-M files, 52 run the program and 48
load only; 4 Silicon Labs files are partial and do not load alone.

## 0. Decide what it is, and whether it is there already

```bash
embeddyn mechatronics target find <PART>           # all of the below in one
embeddyn mechatronics board list --chips <name>    # chips and boards whose file name contains it (stm32l476)
python -c "from embeddyn.mechatronics.boardkit import chips; print(chips.find('STM32L476RG'))"
                                                   # a full part number: (platform, exact) or None; False = only a relative
head -1 R/platforms/cpus/<vendor>/<part>.repl     # "// UNFINISHED: why" = there but hidden
embeddyn mechatronics board find <BOARD>           # a development board or module by its board name (Zephyr's index)
ls embeddyn/agents/mcu_emu/profiles/             # the agents' chip profiles
grep -i <part> embeddyn/mechatronics/boardkit/fpgas.json
```

| It is | Runs | Path |
|---|---|---|
| **MCU** | bare-metal firmware from on-chip flash | section 1 |
| **FPGA** | a bitstream (soft cores inside it: section 2 too) | section 2 |
| **SoC** | a boot loader and an operating system from external memory | section 3 (and 1 for the core) |
| **SOM** | an MCU or SoC with its memory and parts on a module, on a carrier board | section 4 (after 1 or 3) |

A relative of the part (same die, other package or memory size, a block more or less) is usually one new `.repl` that `using`s
the relative and changes the memory sizes, plus the pins: `target new PART --like RELATIVE`, then add what the data sheet says
differs (a block Renode has no model for is a `Tag` in `sysbus: init add:`), `target check ... --finish`. Do that and stop; do not
copy models. Worked example: the STM32L486 is the STM32L476 with AES, four lines on top of it.

## 1. MCU

1. **Facts** (`mcu-facts-extraction`): a profile JSON in `E/embeddyn/agents/mcu_emu/profiles/<chip>.json` (keys `name, description,
   env_defaults, toolchain, files, image, memory, renode{platform, pc_command, notes}, debug, reference`), the SFR map, vector order,
   pins, clocks. Data sheets and SVD files stay outside the repositories; the profile points at them by environment variable.
2. **Core.** If `R/src/Infrastructure/src/Emulator/Cores/tlib/arch/` has a correct core for it, go on. If not: `mcu-cpu-core`, then
   `mcu-differential-testing` against a vendor simulator or a second reference, then `renode-tlib-core-integration`.
3. **Chip file** `R/platforms/cpus/<vendor>/<part>.repl`: CPU, interrupt controller, memories at their real addresses and sizes,
   then the peripherals (`renode-peripheral-models`, in the order the workflow skill gives). Until a program runs on it, its first
   line is `// UNFINISHED: <why>`; `chips._usable` hides such a file everywhere in embeddyn. Remove the line only when step 4 passes.
4. **First proof**: `embeddyn mechatronics target check cpus/<vendor>/<part> --finish` when it runs the program (a Cortex-M with a
   UART it knows); it refuses `--finish` after a load-only check. Otherwise add the chip to `R/tests/chip-files/uart.py` (dict `T`: `'vendor/part': (cflags, code address, stack, uart
   name, uart base, mode, init)`; a UART of a new register style is a new `MODE` branch in `uart.c`) and, for a new interrupt
   controller, a case in `interrupts.py`. Run `RENODE_BIN=./renode python3 tests/chip-files/uart.py vendor/part`: it must print OK.
5. **Peripheral tests** (`renode-firmware-tests`): a small program per peripheral with computed expectations; then the detail pass.
6. **What embeddyn needs to know beyond the `.repl`**:
   * pin names: `Chip.pin` in `E/embeddyn/mechatronics/boardkit/chips.py` already reads `P<port><n>` styles; a new naming needs a
     pattern there, and ADC channels need a row in `chips._ANALOG`;
   * the debugger: `E/embeddyn/mechatronics/emusetup.py` (`family()`, `gpio_location()`, `launch_configuration()`) writes env.sh,
     debug.sh, gdb.sh and the VS Code launch for cortex-debug. A family it does not know gets an entry there; a core without a
     vendor GDB gets one from `E/tools/gdb-mcu/build.sh`. The OpenOCD target for real hardware is in
     `E/externals/openocd/tcl/target/` and its list is `python3 tools/programmer_catalog.py` (`--check` in tests);
   * the package pinout for the Pins workspace: a `BoardDef` in `E/externals/pin_configurator/boards/` (made by its
     `package_generator`) registered in `boards/__init__.py`.
7. **A board to run it on**: a built-in board is a `DevBoard` in `E/embeddyn/mechatronics/devboards.py` (`platform`, `console`,
   LEDs, buttons, displays; demo program in `examples/mechatronics/firmware/devboards/bin/<id>.elf`), then
   `python -m embeddyn.mechatronics.devboards scripts`. A user's board is a `board.yaml` (`embeddyn mechatronics board new <MCU>`,
   guide `docs/guides/your-own-board.md`).
8. **Real firmware** (`real-firmware-bringup`) when the user has some.

**Done when**: the chip is offered by `board list --chips`, `uart.py` passes, the peripheral tests pass, `pytest
tests/mechatronics/test_boardkit.py tests/mechatronics/test_devboards.py tests/mechatronics/test_emusetup.py` passes, and
`debug.sh` stops at `main` in a debugger.

## 2. FPGA

1. **Is the family there?** The bitstream readers live in `E/externals/renode/tools/fpga_emulator/FPGA-Emulation-Pilot`:
   `lattice/icestorm.py` (iCE40), `lattice/trellis.py` (ECP5), `xilinx/{xray,spartan6,virtex2,virtex4}.py`, `gowin/apicula.py`,
   `intel/` through `netlist_entry.py` (Arria 10 from a Quartus netlist). embeddyn's own names for parts are `FAMILIES` in
   `E/embeddyn/mechatronics/fpga/__init__.py` (a regex per family; Series-7 part numbers are parsed by `SERIES7`).
2. **A new device of a known family**: its grid/tile database from the open project (Project X-Ray, Trellis, IceStorm, Apicula),
   then the part number into `FAMILIES`/`SERIES7` when it is a new die or package.
3. **A new family**: a reader module with a `FRONTEND` name, a branch in `run.py` `import_bitstream()`, and a case in
   `cases/<name>/case.json` (`bitstream.frontend, image, device, constraints`) with a bitstream built by the open toolchain (or the
   vendor's, never committed). `tests/test_families.py` must run it.
4. **JTAG and programming**: the IDCODE, IR length and family go into `E/embeddyn/mechatronics/boardkit/fpgas.json` with
   `python3 tools/jtag_parts.py` (never by hand; `--check` in tests); the programmer list with `tools/programmer_catalog.py`.
5. **With an MCU**: an `FpgaSlot` on a `DevBoard` (see `launchxl_f28069m_fpga`, `artix7_riscv`) and the guides
   `docs/guides/fpga-mcu-spi.md`, `docs/guides/soft-mcu-in-fpga.md`.

**Done when**: a bitstream for the part runs in the pilot with the expected I/O, `tests/mechatronics/test_fpga.py` and
`test_jtag_*.py` pass, and `embeddyn.mechatronics.fpga` recognises the part number through `FAMILIES`.

## 3. SoC (an operating system boots on it)

Follow section 1 for the core and the on-chip peripherals; the differences:

1. The chip file `R/platforms/cpus/<vendor>/<soc>.repl` holds what is on the die; DRAM size belongs to the board file.
2. Boot order: boot ROM behaviour (or a `before` monitor line that sets the CPU where the ROM leaves it), then U-Boot, then the
   kernel, then a root file system. Put the scripts in `R/tools/<soc>/` (`README.md`, a peripheral list, `*.resc` for each stage,
   a Robot test that waits for the shell prompt). Worked examples: `R/tools/mpc5200/` (phyCORE board, U-Boot, Linux) and
   `R/tools/arria10/` (HPS bare metal, fabric, Linux).
3. Boot images are built from sources in the temporary folder; images, ROM dumps and vendor binaries are never committed.
4. A profile in `E/embeddyn/agents/mcu_emu/profiles/` and tests in `E/tests/agents/test_mcu_emu.py` (see
   `test_mpc5200b_profile`, `test_build_and_run_mpc5200b_periph`, and the Arria 10 pair).

**Done when**: a bare-metal peripheral test passes, U-Boot prints its prompt, and Linux reaches a shell under the Robot test.

## 4. SOM (a module on a carrier)

embeddyn has no separate module concept; a module is a **board file** and the carrier is a **board** on top of it.

1. `R/platforms/boards/<module>.repl`: `using "platforms/cpus/<vendor>/<chip>.repl"`, then what the module carries: DRAM, flash
   (`Parts/SerialNorChips.cs` for serial NOR, the MTD models for NAND), PMIC, Ethernet PHY, and the crystal frequencies as properties of the clock models (a `DevBoard` can
   add more with `fixes` monitor lines). Pattern: `R/platforms/boards/phycore-mpc5200b-tiny.repl`.
2. The carrier: a `board.yaml` with `platform: boards/<module>` and the carrier's parts (connectors, LEDs, sensors) as `parts`,
   or a `DevBoard` with `shields` for add-on boards. A company's module goes into its private library (`library/<lib>/...`),
   not into a repository.

**Done when**: the module's own program or boot loader runs from the module board file, and the carrier's parts answer.

## 5. Write it down and hand it over

* `docs/guides/dev-boards.md` (board table) and `docs/guides/your-own-board.md` (which chips are hidden) when they change;
  `python tools/check_docs.py`.
* Order of commits: Renode Infrastructure, then the Renode repository (its submodule pointer and platforms), then embeddyn's
  `externals/renode` pointer and its own files. Push only what the user asked for.
* `emulation-privacy-hygiene` before every commit.

## Pitfalls

* Memory from a relative is the classic error: flash and RAM sizes and the SRAM2 or CCM addresses differ by package and suffix.
  Read them from the part's own data sheet.
* A file that loads is not a chip that runs. Without the `uart.py` proof or a `target check` that ran the program, keep
  `// UNFINISHED`.
* A board file without `using` or a `CPU.` line is hidden on purpose (it only adds parts); do not "fix" that.
* The chip list is cached by file time (`chips._usable`): after editing a `.repl` in place, a running Lab may need a restart.
* Vendor SDK start-up code, linker scripts, ROMs, bitstreams and data sheets are reference material, not repository content.
  GPL code from a vendor or a project must not be copied into a permissively licensed model.
* A shared Renode tree may be rebuilding for someone else; build and test with your own output folder (see the workflow skill).
