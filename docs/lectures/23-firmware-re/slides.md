---
lecture: 23
title: Firmware RE
subtitle: What is in this image? ELF, HEX and raw binaries in the Lab
intro: >
  Welcome to the first lecture of part two, where each lecture takes one workspace of the embeddyn Lab. This one is
  the Firmware R E workspace: you open a firmware image and find out what it contains, where it goes in memory,
  how it starts, and what it should not contain.
---
# You will learn

- the three containers a firmware comes in: **ELF**, **Intel HEX**, **raw binary**, and what each one keeps
- the **Firmware RE** workspace: store, analyze, and its six tabs
- how a Cortex-M image starts: **vector table**, **reset vector**, **Thumb** addresses
- to read a small function in the **disassembly**
- what the **findings** flag, and what your build leaks

Note: By the end of this lecture you will know the three containers a firmware image comes in and what each keeps
of your program. You will use the Firmware R E workspace and its six tabs. You will see how a Cortex M image
starts from its vector table, read a small function in the disassembly, and know what the findings warn about,
including things your own build leaks without you noticing.

---
# Why look inside an image?

- A supplier hands you a **binary** and no source
- A board comes back from the field: **which build** is on it?
- Before a release: **no keys, no debug back doors, no surprises** in what you ship
- A size or a start address is wrong and the board does not boot

Note: Why would you look inside a firmware image? A supplier may give you a binary without source. A board comes
back from the field and you need to know which build it runs. Before a release you want to be sure that no keys,
no debug back doors and nothing unexpected goes out with it. And when a board does not boot, the image often
tells you why: a wrong start address or a section that ended up in the wrong memory.

---
# One program, three containers

| | ELF | Intel HEX | raw binary |
|---|---|---|---|
| bytes to flash | ✓ | ✓ | ✓ |
| their addresses | ✓ | ✓ | — |
| sections, symbols | ✓ | — | — |
| debug info, file names | ✓ (`-g`) | — | — |

```bash
arm-none-eabi-objcopy -O ihex   re-demo.elf re-demo.hex
arm-none-eabi-objcopy -O binary re-demo.elf re-demo.bin
```

Note: The same program comes in three containers. The E L F file from the linker has everything: the bytes, their
addresses, the sections, the symbols, and with minus g the debug information. An Intel hex file keeps only the
bytes and their addresses. A raw binary keeps only the bytes, starting at the first one. Both are made from the E L F
with object copy. The less a container keeps, the more you must find out yourself.

---
# The example: re-demo on a NUCLEO-L476RG

`examples/lectures/23-firmware-re/` — `re-demo.elf`, `.hex`, `.bin`, source in `firmware/`

- Prints a banner on USART2, toggles LD2, sums a sine table with `checksum8()`
- A debug switch and a **key left in by mistake**: something for the findings
- `make -C examples/lectures/23-firmware-re/firmware` (arm-none-eabi-gcc)
- In Renode: `re-demo 1.0 (lecture 23)`, then `step 00 sum a8`, `step 01 sum a8` …

Note: The example is a small program for the NUCLEO L 4 76 board. It prints a banner on the serial port, toggles
the green LED and sums a sine table with a checksum function. It also has a debug switch and a key that someone
forgot to take out, so the findings have something to find. Make builds the three files from the source. In Renode
it prints its banner and then a line per step.

---
# The workspace: store, analyze, read

![The Firmware RE workspace: an ELF's summary with its facts and findings](../../images/lab-firmware.png)

Note: Open the workspace with Alt 4. Upload a file and press store locally: it goes into the Lab's own store under
its S H A 2 56 hash, and nothing leaves your computer. Pick it as the firmware asset and press analyze. The summary
shows the format, the size, the entropy and the hash, then the facts and the findings. Here it found an E L F for
the Arm machine with its entry at hex 8 million 1 81.

---
# Facts: how the image starts

- **Entry** `0x08000181`: odd, so **Thumb** code at `0x08000180` — `Reset_Handler`
- **Load segments**: `0x08000000 → 0x08000000`, 596 B — code and constants in flash
- `0x08000254 → 0x20000000`, 0 B in the file, 4 B in memory — `.bss`, cleared at start-up
- Initialised `.data` would be **loaded** in flash and **copied** to its RAM address

Note: The facts tell you how the image starts. The entry address ends in 1. On a Cortex M that is not an odd
address: the lowest bit says Thumb, and the code starts one byte lower, at the reset handler. The load segments
say where the bytes go. The first puts 596 bytes into flash. The second has no bytes in the file but 4 in memory:
that is the B S S, which the start up code clears. Initialised data would be stored in flash and copied to R A M.

---
# Findings: what should not be there

| Finding | Why |
|---|---|
| Possible API key identifier | `api_key=0000-demo-not-a-secret` in `.text`, behind a magic value |
| Debug marker present | the string `debug: uart echo on` |

- Heuristics over the bytes: `password=`, `api_key`, PEM, `http://`, `telnet`, `debug`, entropy > 7.7
- A hint where to look, **not** a verdict

Note: The findings are simple heuristics over the bytes. Here they catch the key someone left in, together with
the back door that prints it when a variable holds a magic value. The debug marker comes from the debug banner.
The list is short: passwords, keys, P E M armour, unencrypted U R Ls, telnet, the word debug and a high entropy.
Treat a finding as a place to look, not as a vulnerability.

---
# Sections and symbols

![Symbols of re-demo.elf, by address](symbols.png)

Note: The symbols tab lists every named symbol by address. The vector table is 64 bytes at the start of flash,
16 words. The functions have odd addresses because they are Thumb code: checksum 8 at hex 8 million 5 D is 24 bytes
long, main is 264. The objects are the banner, the sine table and the leftover key, and the debug variable sits in
R A M at hex 2 followed by seven zeros.

---
# Strings: what the build tells about you

![Strings of re-demo.elf](strings.png)

- The banner and the debug text, as expected
- Debug info keeps **file and folder names**: the compiler's include folder here
- Build with `-ffile-prefix-map=$(CURDIR)=.` or your home folder ships in every ELF

Note: The strings tab shows the banner and the debug text. It also shows file and folder names from the debug
information: here only the compiler's include folder, because the Makefile maps the source folder to a dot. Without
that option every E L F you hand out carries the folder you built it in, often with your user name in it. Check
your own builds for this before you ship them.

---
# Disassembly: reading checksum8

![Disassembly of re-demo.elf](lab.png)

```
0800005c  add   r1, r0          ; end = data + length
0800005e  movs  r3, #0          ; sum = 0
08000060  cmp   r0, r1          ; done?
08000062  bne   0x0800006a
08000064  rsbs  r0, r3, #0      ; return -sum
08000068  bx    lr
0800006a  ldrb  r2, [r0], #1    ; sum += *data++
```

Note: The disassembly decodes every executable section with Capstone. The checksum function is short enough to
read. It turns the length into an end pointer and clears the sum. The loop loads a byte and adds it. At the end it
returns minus the sum, the two's complement, so that data plus checksum add up to zero. Reading compiled code is
mostly this: find the loop, find what goes in and what comes out.

---
# The HEX file: bytes and addresses

![re-demo.hex: 41 records, one range](hex.png)

- Range `0x08000000 – 0x08000254`, end exclusive: 596 bytes, the same as the ELF's flash segment
- An extended linear address record (type 04) sets the upper 16 bits: `0800`
- No symbols, no sections: only where the bytes go

Note: The hex file keeps the bytes and their addresses. The workspace merges its records into ranges: one range
from hex 8 million to 8 million 2 54, 596 bytes, exactly the E L F's flash segment. The upper half of the address
comes from an extended linear address record. Everything else, the names, the sections, the debug information, is
gone.

---
# The raw binary: you supply what it forgot

![re-demo.bin analyzed as cortex_m4](bin.png)

- Set **Architecture** `cortex_m4`: word 0 = initial SP `0x20018000` (end of 96 KB SRAM1), word 1 = reset `0x08000181`
- The disassembly starts at **0**: the BIN does not know it belongs at `0x08000000`
- Its first 64 bytes are the vector table: **data**, decoded as nonsense instructions

Note: A raw binary has no header at all, so you supply the architecture. With cortex M 4 the workspace reads the
vector table: word zero is the initial stack pointer, the end of the 96 kilobyte R A M, and word one is the reset
vector, the same odd address as the E L F's entry. The binary does not know where it belongs, so its disassembly
starts at zero, and its first 64 bytes are the vector table, which is data and decodes as nonsense instructions.

---
# The same report from the command line

```bash
embeddyn studio analyze re-demo.bin --architecture cortex_m4 --output report.json
python -c "import json; r = json.load(open('report.json')); print([f['message'] for f in r['findings']])"
```

- One JSON report: format, facts, sections, symbols, strings, findings, disassembly
- In CI: fail the release build when a finding appears that was not there before

Note: The same analysis runs without the Lab. The studio analyze command writes the report as J SON, with the
same facts, symbols, strings and findings. That makes it easy to put into a release pipeline: compare the findings
with the last release and stop the build when a new one appears.

---
# Homework

**What is in this image?** — `examples/lectures/23-firmware-re/homework/`

- `mystery.elf`, `mystery.hex`, `mystery.bin`: one program, no source
- 14 answers into `answers.yaml`: formats, entry, HEX range, vector table, `crc16_update`, its **polynomial**,
  the version string, the finding and its URL
- `python examples/lectures/23-firmware-re/homework/check.py …/answers.yaml` grades them

Note: Your homework is an image without source, in all three containers. Find fourteen facts with the workspace:
the formats, the entry, the range of the hex file, the vector table of the binary, the address and size of the
C R C function, the polynomial it uses, which you will only find in its disassembly, the version string, and the
finding with the address it is about. The check script tells you which answers are right.

---
# Summary

- **ELF** keeps everything, **HEX** bytes and addresses, **BIN** only bytes: supply the architecture
- A Cortex-M image starts at its **vector table**: SP, then the odd **reset vector** (Thumb)
- **Symbols** and **Disassembly** to read code, **Strings** and **Findings** to see what leaks
- `embeddyn studio analyze` for the same report in a pipeline

Note: To sum up: the E L F keeps everything, the hex file keeps bytes and addresses, and the binary only bytes, so
you add the architecture yourself. A Cortex M image starts at its vector table with the stack pointer and the odd
reset vector. Symbols and disassembly let you read the code; strings and findings show what the image gives away.
And the same report runs from the command line, ready for a release pipeline.
