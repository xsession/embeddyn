# Firmware RE

Open a firmware file and see what is in it: format, memory map, symbols, strings, peripherals and disassembly.

| | |
|---|---|
| **Open it** | the chip button of the activity bar, or **Alt+4** |
| **Needs** | the `studio` extra for ELF details and disassembly (`pyelftools`, `capstone`). Without it you still get format, strings and findings |
| **Works on** | ELF (`.elf`, `.out`, `.axf`), TI COFF, Intel HEX, UF2 and raw binaries. A file is copied into the Studio data folder and stays on this computer |

![The Firmware RE workspace: an ELF's summary](../images/lab-firmware.png)

## When to use it

- You got a binary without sources and want to know what chip it is for and what it does.
- You want to check a release: is the debug build shipped, is there a password or a key in the strings?
- You read the flash back from a board and want to know if it is the same as your build.
- You have a raw `.bin` and do not know its load address.

## Your first five minutes

The example is the demo program of lecture 23, in three formats.

1. Press **Alt+4**. Under **Upload firmware** choose `examples/lectures/23-firmware-re/re-demo.elf` and press
   **Store locally**. The file is now a *firmware asset* and is chosen under **Firmware asset**.
2. Press **Analyze**. The **Summary** shows the format, size, entropy and SHA-256, then the facts (machine, entry
   address, segments) and the findings.
3. Open **Symbols**: the functions and variables by address. Open **Strings**: the texts in the file.
4. Open **Disassembly** to read the code, and **Memory map** to see what each part of the image looks like.
5. Now the hard case. Store `re-demo.bin` too, choose it, type `cortex_m4` under **Architecture** and press
   **Analyze**. A raw file has no addresses, so the Summary proposes load addresses with its reasons. Confirm one.
6. Compare the two: with `re-demo.elf` as the asset, choose `re-demo.bin` under **Compare with** and press
   **Compare by address**. The **Compare** tab says whether they are the same at every address.

## What is on the screen

| Control | What it does |
|---|---|
| **Upload firmware** + **Store locally** | stores the file by its SHA-256. An SVD file is stored the same way |
| **Firmware asset** | the stored file to look at |
| **Architecture** | for raw files: `cortex_m4`, `arm`, `riscv32`, `x86_64` … An ELF names its own |
| **Load address (raw files)** | where a raw file starts in memory. Empty: found from the vectors |
| **Analyze** | makes the report and shows it in the tabs |
| **Chip marking** | what is printed on the chip, to decide between chips of a family |
| **SVD file of the chip** | gives every peripheral register its name |
| **Compare with**, **Compare by address** | a second asset, byte by byte at the same addresses |

The report tabs:

| Tab | What it shows |
|---|---|
| **Summary** | format, size, entropy, hash, facts and findings |
| **Memory map** | the image by address: code, text, tables, erased, compressed or encrypted |
| **Sections**, **Symbols**, **Strings** | what an ELF names, and the texts of any file |
| **Peripherals** | which chips the code may be for, and the registers it reads and writes |
| **Disassembly**, **Hex** | the code and the first bytes |
| **Compare** | the differences to the second asset |

Findings are hints from the bytes (a password-like text, a high entropy). They tell you where to look. They do not
prove a weakness.

## The report, with pictures

The pictures show the FreeRTOS example `examples/mechatronics/firmware/freertos-tasks-l476.elf`.

**Symbols** lists functions and variables with their address and size. Sort by size to see what fills the flash.

![Symbols of a FreeRTOS program](../images/lab/firmware-symbols.png)

**Memory map** shows the image by address in pieces of 256 bytes, coloured by what is likely in them. In a dump
from a chip you see here where code ends and erased flash begins.

![The memory map](../images/lab/firmware-map.png)

**Peripherals** answers "which chip is this for?". The Lab compares the addresses that the code uses, the stack and
the load address with the chips that Renode describes. Each line says what speaks for a family and what against it.
Choose an **SVD file of the chip**, and the registers below get their names.

![Chips the program may be for, and the registers it uses](../images/lab/firmware-chip.png)

**Disassembly** has the address, bytes, instruction and operands.

![The disassembly](../images/lab/firmware-disassembly.png)

## The source of a program

A firmware part on the schematic knows where its program comes from. Click it with the right button, or look under **Source** in its properties:

| Entry | What it does |
|---|---|
| **Edit the source in VS Code** | opens the folder with the source and the build script, with the main file. When a part has several boards, the properties list each program: a click opens that one |
| **Pin configurator** (menu: **Open in the pin configurator**) | opens its pin plan in [Pins](pins.md), or makes one |
| **Choose the folder…** | for a source that the Lab does not find, or finds wrong. It is kept in the project |

The Lab looks for a folder with the program's name beside it, then for a project above it (CMake, Make, PlatformIO, Arduino, CubeMX, Cargo), then for the
folder that the compiler wrote into the `.elf` file. It uses VS Code or VSCodium. For another editor set the environment variable `EMBEDDYN_EDITOR`
to its command before the Lab starts. The program is not built or loaded anew by itself: run its build script, then **Run**.

## How it connects to the rest

- A stored firmware is offered in [Emulation](emulation.md) (run it), in the [Monitor](monitor.md) (variable
  names) and in [Logs](logs.md) (addresses become function names).
- **Chip marking** offers the markings read in the **Scan** view of [Design](design.md).
- A read-back from a real chip comes from the [Debug probe](probe.md) workspace.
- The same reports without the Lab: `embeddyn studio analyze`, `embeddyn studio compare`,
  `embeddyn studio peripherals`.

## Go deeper

- Reference: [Firmware RE workspace](../reference/lab.md#firmware-re-workspace) and
  [load address, chip and register names](../reference/lab.md#load-address-chip-and-register-names).
- [Lecture 23: Firmware RE](../lectures/23-firmware-re/index.md), with a graded homework.
- [Firmware reverse engineering](../REVERSE_ENGINEERING.md): containers and what is read from each.
