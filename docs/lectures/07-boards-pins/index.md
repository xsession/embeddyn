# Lecture 7 — Boards, parts and pins

From a microcontroller to the board it sits on: a NUCLEO-L476RG dev board in Renode with its LED, user button and
console bound the right way round, a board of your own as a `board.yaml`, the Pins workspace and bindings generated
from a pin plan, and a private library for company boards.

<video controls preload="metadata" width="100%" src="video/lecture-07.mp4">
  <track kind="subtitles" srclang="en" label="English" src="video/lecture-07.vtt" default>
</video>

**Slides:** [HTML](slides.html) (arrow keys, `N` shows the notes) · [PDF](slides.pdf) ·
[source](https://github.com/xsession/embeddyn/blob/main/docs/lectures/07-boards-pins/slides.md)

## You will learn

- what a dev board part brings into a project: the Renode machine, a demo, LED, button and console bindings;
- how `gpio_state` and `gpio` bindings read and drive pins, and how `invert` handles active-low parts;
- how a board of your own is described in a `board.yaml` (`embeddyn mechatronics board new | import | check`) and
  the five ways into the Lab's **＋ Add component…**, **Board** editor;
- what the **Pins** workspace and the pin configurator do, and how `bindings-from-pinplan` writes bindings from a pin
  plan;
- how a **private library** keeps company boards, parts and designs outside embeddyn.

**Needs:** Renode (`RENODE_BIN`). The demo firmware is in the repository
(`examples/mechatronics/firmware/devboards/bin/nucleo_l476rg.elf`).

## Example: a NUCLEO-L476RG

`examples/lectures/07-boards-pins/nucleo-blink.yaml` — the board instance the Lab's *Dev boards* list makes for a
NUCLEO-L476RG: the generated script `examples/mechatronics/renode/devboards/nucleo_l476rg.resc` (the board file
`platforms/boards/st/nucleo_l476rg.repl` of the Renode tree), the demo firmware, LD2 on PA5, B1 on PC13 (active low,
`invert: true`) and the console on USART2. A function generator holds B1 from 1.0 to 1.8 s.

```bash
export RENODE_BIN=/path/to/renode
embeddyn mechatronics run examples/lectures/07-boards-pins/nucleo-blink.yaml -o nucleo.csv
embeddyn lab examples/lectures/07-boards-pins/nucleo-blink.yaml
```

Measured with Renode 1.16.1 (the custom-cores build), 2.5 s of virtual time in about 20 s of wall time:

| Metric | Value |
|---|---|
| `blinks.crossings` (LD2 switching on before 1.0 s) | 6 |
| `idle.mean` (LD2 on, 0 to 1.0 s) | 0.48 |
| `held.min` (LD2 while B1 is held, 1.05 to 1.8 s) | 1.0 |

The console says `blink 1` at 0.09 s and then every 0.16 s, `button pressed` at 1.01 s and `button released` at
1.81 s, and reaches `blink 16` at 2.49 s.

**Real Renode only.** `--mock` replaces every firmware instance with a PI stand-in on fixed `firmware.*` signals; a
board has none of them, so its LED never lights and every check fails. The example, the starter and the solution
therefore say `mock: false` and `skip_unless: EMBEDDYN_LECTURE_RENODE`: `tests/lectures` runs them against real Renode
when that variable is set, and skips them otherwise.

```bash
EMBEDDYN_LECTURE_RENODE=1 RENODE_BIN=/path/to/renode python -m pytest tests/lectures -k 07-
```

A board of your own starts with

```bash
embeddyn mechatronics board list --chips l476          # chip cpus/st/stm32l476, board boards/st/nucleo_l476rg
embeddyn mechatronics board new STM32L476RG --name "Lecture board" -o work/lecture_board
```

and bindings can be generated from a pin plan with
`embeddyn mechatronics bindings-from-pinplan board.pinplan.json --device device.json`, which maps GPIO, GPIO_IN, PWM
and ADC pins and reports bus pins (UART, SPI, I²C, CAN) instead of binding them.

## Homework: find the real pins

`examples/lectures/07-boards-pins/homework/` — the NUCLEO with two bindings written from a quick look: "LD2 is D13"
and "B1 gives 1 when pressed". The LED is never seen and the button works backwards. Find LD2's port pin and B1's
polarity and make `embeddyn mechatronics verify … --check scenarios` pass (needs Renode, as the example). The task is
in the folder's `README.md`; a solution for instructors is in `homework/solution/`.

## Read more

- [Dev boards in the Lab](../../guides/dev-boards.md) — every board, its parts, your own firmware
- [Bring your own board into the Lab](../../guides/your-own-board.md) and [import a board](../../guides/import-a-board.md)
- [Pin configurator](../../tools/pin-configurator.md) and
  [Tutorial 13: from pinout to debugger](../../tutorials/mspm0c1104-pinout-debug.md)
- [A private library for your company's boards](../../guides/private-library.md)
- [Renode firmware-in-the-loop](../../reference/renode.md) — binding kinds; [CLI reference](../../reference/cli.md)
