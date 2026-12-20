# Lecture 23 homework: what is in this image?

You are handed a firmware image for a NUCLEO-L476RG in three forms and no source: `mystery.elf`, `mystery.hex` and
`mystery.bin`. Find out what it is with the Lab's **Firmware RE** workspace (Alt+4) and write your answers into
[`answers.yaml`](answers.yaml).

## What to find

1. The **format** the Summary shows for each of the three files.
2. From the ELF: its **machine** and its **entry** address.
3. From the HEX: the address range its data covers (Container metadata, `ranges`: first address and the end,
   which is one past the last byte).
4. From the BIN: analyze it with the architecture **cortex_m4**. Its vector table gives the **initial stack
   pointer** (word 0) and the **reset vector** (word 1). Is the reset vector the ELF's entry?
5. The **address and size** of the function `crc16_update` (Symbols).
6. The **polynomial** of the CRC: the constant `crc16_update` XORs into the CRC (Disassembly; look for a
   `movw` near its address).
7. The **version** string (Strings).
8. The warning in the Summary's **Findings**, word for word, and the **address** it is about.

## Grading

```bash
python examples/lectures/23-firmware-re/homework/check.py examples/lectures/23-firmware-re/homework/answers.yaml
```

It prints one line per answer and exits 0 when all 14 are right. Numbers may be hex (`0x08000000`) or decimal.

## Hints

- Upload each file with **Store locally**, pick it as the firmware asset, and press **Analyze**. The architecture
  field matters only for a raw binary: an ELF says what it is.
- A Cortex-M address with its lowest bit set is the address of Thumb code plus one: the function itself starts at
  the even address below it.
- Without the Lab: `embeddyn studio analyze FILE [--architecture cortex_m4] --output report.json` writes the same
  report as JSON.

Do not read `../firmware/mystery.c` before you have answered: it is the source of the image.
