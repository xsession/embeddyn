---
name: firmware-on-a-board
description: Run real firmware on an emulated board in embeddyn (Renode), read its console, connect its pins and buses (UART, CAN). Use for STM32, Arduino, Pico and other boards.
version: 1.0.0
metadata:
  hermes:
    tags: [embeddyn, simulation, mechatronics]
    category: embeddyn-lab
---

# Firmware on an emulated board

The chip is emulated instruction by instruction by Renode; the firmware is the same file that goes onto the real board.

## Steps

1. `part_search` with the board or chip: `nucleo l476`, `arduino uno`, `pico`. Dev boards have ids that begin with `devboard_`.
2. `part_info`: the text says whether the board brings a demo or needs your firmware, and which file (ELF, HEX).
3. `part_add`. The board comes with its LEDs, buttons and console (`also_added`).
4. Your own firmware: `part_set {"name": "mcu", "firmware": "build/app.elf"}`, relative to the project's folder.
5. `project_check`: "has no firmware" means step 4 is missing.
6. `run` with a **short** time first: 0.3 to 1 s. Emulation is slower than reality: 1 s took about 10 s on a desktop computer.
7. Read `text_output`: what the firmware printed, the last 12 lines of each console.

## Example

```
part_add {"part": "devboard_nucleo_l476rg", "name": "mcu"}
run      {"duration_seconds": 1.0}
```

gives `mcu.console`: "embeddyn dev-board demo on NUCLEO-L476RG ...", "blink 1", "blink 2", ... and the LED signal `mcu.ld2`.
A button is a switch part: press it for a run with `run {"inputs": {"mcu_b1": 1}}`.

## Pins

`project_show {"part": "mcu"}` lists the pins the emulation offers. A board that has only LEDs and buttons there has no other pin in the
project yet. Adding ADC, PWM or GPIO pins needs bindings: `docs_read {"page": "guides/firmware-bindings.md"}`. For a complete example open the
project `rc-servo-stm32l476`: ADC in, servo pulse out, a servo model as the load.

## Buses

Two boards talk over a **bus**: add one with `part_add {"part": "bus", "name": "can"}` and connect the event pins (`can:tx`,
`can:rx`, `serial:tx`, `serial:rx`) of both boards to it. A UART **console** (`uart:console`) goes to a serial monitor, never to a bus.
The example `serial-link` has two STM32F405 on one UART line.

## When it does not work

| Seen | Reason |
|---|---|
| no text at all | wrong UART, clock not set up, or the program crashed early; run longer once, then look at the firmware |
| "No such variable: $bin" | no firmware is set |
| "Renode script failed" | the message names the line; a file is missing or the program is for another chip |
| the time limit stops the run | shorter `duration_seconds`, or a larger `wait_seconds` |

To bring a *new chip* into Renode use the `mcu-emu` server and its skill `mcu-emulation-workflow`, not this one.
