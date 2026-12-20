# Lecture 23 — Firmware RE

The first lecture of part two, where each lecture takes one workspace of the Lab. The **Firmware RE** workspace
opens a firmware image as an ELF, Intel HEX or raw binary. It shows where the image goes in memory and how it
starts, lets you read its code, and flags what it should not contain.

<video controls preload="metadata" width="100%" src="video/lecture-23.mp4">
  <track kind="subtitles" srclang="en" label="English" src="video/lecture-23.vtt" default>
</video>

**Slides:** [HTML](slides.html) (arrow keys, `N` shows the notes) · [PDF](slides.pdf) ·
[source](https://github.com/xsession/embeddyn/blob/main/docs/lectures/23-firmware-re/slides.md)

## You will learn

- what an **ELF**, an **Intel HEX** file and a **raw binary** keep of a program, and how `objcopy` makes one from
  another;
- the [Firmware RE workspace](../../reference/lab.md#firmware-re-workspace): store, analyze, and its Summary,
  Sections, Symbols, Strings, Disassembly and Hex tabs;
- how a Cortex-M image starts: the **vector table**, the **initial stack pointer**, the **reset vector** and why
  Thumb addresses are odd;
- to read a small function in the **disassembly**;
- what the **findings** flag, and how to keep your own folder names out of the images you ship.

**Needs:** the Python package with the `studio` extra (`pyelftools`, `capstone`). To rebuild the firmware:
`arm-none-eabi-gcc`. To run it: Renode (optional).

## Example: re-demo on a NUCLEO-L476RG

`examples/lectures/23-firmware-re/` — `re-demo.elf`, `re-demo.hex` and `re-demo.bin`, built from `firmware/re-demo.c`
for the STM32L476RG. It prints a banner on USART2 (the ST-LINK's serial port), toggles LD2 and sums a sine table
with `checksum8()`. It also carries a debug switch and a key left in by mistake, behind a magic value, so the
findings have something to find.

```bash
make -C examples/lectures/23-firmware-re/firmware             # re-demo.{elf,hex,bin} and homework/mystery.*
embeddyn studio analyze examples/lectures/23-firmware-re/re-demo.elf --output re-demo.json
embeddyn lab                                                  # then Alt+4: Firmware RE
```

The Makefile builds with `-ffile-prefix-map=$(CURDIR)=.`, so the debug information names `./re-demo.c` and not the
folder it was built in.

What the workspace finds:

| | `re-demo.elf` | `re-demo.hex` | `re-demo.bin` (architecture `cortex_m4`) |
|---|---|---|---|
| Format, size | ELF, 10.3 KiB | Intel HEX, 41 records | Raw binary, 596 B |
| Start | entry `0x08000181` (Thumb: `Reset_Handler` at `0x08000180`) | — | reset vector `0x08000181`, initial SP `0x20018000` |
| Memory | `PT_LOAD` 596 B to `0x08000000`; 4 B of `.bss` at `0x20000000` | range `0x08000000`–`0x08000254` | — (it does not know its address) |
| Findings | possible API key, debug marker | none | possible API key, debug marker |

The **Disassembly** of `checksum8` (24 bytes at `0x0800005c`) is a loop of `ldrb`/`add` that returns `-sum`, so that
the data and its checksum add up to zero. The raw binary's disassembly starts at address 0 and decodes the vector
table, which is data, as instructions. That is a reminder that a raw image needs its load address from you.

Run it in Renode with the NUCLEO-L476RG script of the [dev boards](../../guides/dev-boards.md):

```bash
renode -e '$bin=@examples/lectures/23-firmware-re/re-demo.elf; include @examples/mechatronics/renode/devboards/nucleo_l476rg.resc; showAnalyzer sysbus.usart2; start'
```

It prints `re-demo 1.0 (lecture 23)`, then `step 00 sum a8`, `step 01 sum a8`, … (Renode 1.17.1).

## Homework: what is in this image?

`examples/lectures/23-firmware-re/homework/` — `mystery.elf`, `mystery.hex` and `mystery.bin`, one program for the same
board, and no source. Find 14 facts with the workspace: the three formats, the ELF's machine and entry, the HEX's
range, the binary's vector table, the address and size of `crc16_update`, the polynomial it uses (only its
disassembly shows it), the version string, and the finding with the URL it is about. Write them into
`answers.yaml`. Grading:

```bash
python examples/lectures/23-firmware-re/homework/check.py examples/lectures/23-firmware-re/homework/answers.yaml
```

It prints one line per answer and exits 0 when all are right. The task is in the folder's `README.md`; a solution
for instructors is in `homework/solution/`, and the image's source is `firmware/mystery.c`.

## Read more

- [The Lab: Firmware RE workspace](../../reference/lab.md#firmware-re-workspace) — every tab, format and finding
- [Debug firmware with cortex-debug](../../guides/debug-firmware-cortex-debug.md) — from reading code to stepping it
- [Dev boards](../../guides/dev-boards.md) — the boards and scripts the firmware runs on
