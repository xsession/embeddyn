---
lecture: 7
title: Boards, parts and pins
subtitle: From a microcontroller to the board it sits on
intro: >
  Welcome to lecture seven. Firmware does not run on a chip alone but on a board: LEDs, buttons, a console, sensors,
  each on a pin. In this lecture you put a dev board into a project, bind its pins the right way round, describe a
  board of your own, plan its pins, and keep company boards in a private library.
---
# From a chip to a board

- The chip: a **Renode platform** (CPU, timers, GPIO ports, ADC, UARTs)
- The board: which **pin** drives which **part**, and which way round
- The firmware knows the board only through its pins
- So the bench must know them too: **bindings**

Note: Renode emulates a chip: its processor and its peripherals. A product is a board: an LED on one pin, a button
on another, a console on a UART, a sensor on a bus. The firmware knows the board only through those pins, so the
test bench has to know them as well. That knowledge lives in the bindings, and this lecture is about getting it
right.

---
# Dev boards in the Lab

| You get | From |
|---|---|
| the board, a Renode machine | the board file of the Renode tree |
| a demo program | `examples/mechatronics/firmware/devboards/` |
| an **LED** part for every LED, a **push button** for every button | `devboards.py` |
| a **serial monitor** on the console UART, a **display** card, sensor **sliders** | `devboards.py` |

- `python -m embeddyn.mechatronics.devboards list`: 26 boards, from the NUCLEO-L476RG to an Arduino Mega 2560

Note: The Lab's Dev boards list holds the bench's boards as ready parts. Drag one onto the schematic and it arrives
working: the board as a Renode machine, a demo program, an LED part for each LED, a push button for each button and
a serial monitor on its console. The list in devboards dot py has twenty six boards today.

---
# The example: a NUCLEO-L476RG

```yaml
nucleo:
  domain: firmware
  options:
    backend: renode
    launch: true
    machine: nucleo
    port: auto
    script: ../../mechatronics/renode/devboards/nucleo_l476rg.resc
    firmware: ../../mechatronics/firmware/devboards/bin/nucleo_l476rg.elf
    board: nucleo_l476rg
    uarts: [{name: console, peripheral: sysbus.usart2, signal: nucleo.console}]
```

- The script loads `@platforms/boards/st/nucleo_l476rg.repl` and the demo
- A function generator **presses B1** from 1.0 to 1.8 s

Note: The example is the instance the Lab makes for a NUCLEO L476RG. Its script is generated from the board list and
loads the board file of the Renode tree, then the demo. The console is USART2, the ST LINK's virtual COM port. A
function generator stands in for a finger and holds the user button from one second to one point eight.

---
# Pins and polarity

```yaml
inline_bindings:
  - {signal: nucleo.ld2, object: sysbus.gpioPortA, property: gpio_state, pin: 5,
     invert: false, direction: output}            # LD2: lit when PA5 is high
  - {signal: nucleo.b1, object: sysbus.gpioPortC, property: gpio, pin: 13,
     invert: true, direction: input}              # B1: PC13 low while pressed
```

- `gpio_state`: the pin's level after each step; `gpio`: drive an input pin
- **Active low**: `invert: true` makes 1 mean held, as a person thinks of it
- An LED that is active low inverts the same way

Note: Two bindings make the board usable. The LED binding reads the level of pin A5 after every step. The button
binding drives pin C13 before every step. The NUCLEO's user button pulls its pin low while pressed. That is active
low, so the binding inverts: a one on the signal, the finger pressing, drives the pin to zero.

---
# Running it

```bash
embeddyn mechatronics run examples/lectures/07-boards-pins/nucleo-blink.yaml -o nucleo.csv
```

```text
0.09 s  blink 1                  1.01 s  button pressed
0.25 s  blink 2                  1.81 s  button released
0.89 s  blink 6                  2.49 s  blink 16
```

| Metric | Value |
|---|---|
| `blinks.crossings` (before 1.0 s) | 6 |
| `idle.mean` (LD2 on, before 1.0 s) | 0.48 |
| `held.min` (LD2 while B1 is held) | 1.0 |

Note: The demo blinks LD2 every one hundred and sixty milliseconds of virtual time and counts the blinks on the
console. Six blinks come before the button, and the LED is on about half the time. While the button is held the LED
stays on, and the console says button pressed and button released at the right moments.

---
# The Lab

![The NUCLEO-L476RG in the Lab: board, LED, console and logic analyser](lab.png)

`embeddyn lab examples/lectures/07-boards-pins/nucleo-blink.yaml`

Note: In the Lab the board is one part, and its firmware is chosen in the inspector. The LED part lights with pin
A5, the serial monitor shows the console, and
the logic analyser shows the finger on the button and the LED. Press Run and watch the LED stop blinking while the
button is held.

---
# A board of your own: board.yaml

```bash
embeddyn mechatronics board list --chips l476
embeddyn mechatronics board new STM32L476RG --name "Lecture board" -o work/lecture_board
```

```yaml
id: lecture_board
name: Lecture board
mcu: STM32L476RG
platform: cpus/st/stm32l476
size: [80, 50]
parts:
  - {id: led1, kind: led, label: LED 1, pin: gpioPortA 0, color: green, at: [12, 10]}
  - {id: button1, kind: button, label: Button 1, pin: gpioPortA 1, at: [12, 25]}
```

Note: A board of your own is a folder with a board dot yaml. Board list finds the Renode platform of a chip, and
board new writes a description to fill in: the microcontroller, the size, and the parts with their pins and places.
It came with an LED and a button to start from. The Lab's plus Board editor works on the same file.

---
# Five ways in: Add component, Board

| You have | You get |
|---|---|
| a dev board's name | parts, pins, photo, datasheets, a 3-D model |
| the KiCad project | outline, every part, its pins traced |
| a CubeMX `.ioc` | the pins with their labels |
| a board Renode knows | its LEDs, buttons, displays |
| a photo, or nothing | a picture to click the parts onto |

- `board check BOARD` loads it in Renode, asks every part, starts the firmware; exit 1 on a fault

Note: The plus Board button has five ways in: a dev board by its name, the KiCad design files, a CubeMX project, a
board Renode already knows, or just a photo. Each gives a board dot yaml. Board check then loads the board in Renode,
asks every part for an answer, starts the firmware, and ends with one when something does not work, so it can run in
a pipeline.

---
# The Pins workspace

![The Pins workspace: the pin configurator inside the Lab](../../images/lab-pins.png)

- The **pin configurator**: pins on the package, conflicts, peripheral functions
- Generates a devicetree overlay, `prj.conf`, SysConfig, bare-metal code
- **Firmware project: emulation setup**: Renode scripts, VS Code tasks, cortex-debug, `lab.yaml`

Note: The Pins workspace runs the pin configurator inside the Lab. You assign pins on the package and it finds the
conflicts, then writes what the firmware project needs: a devicetree overlay, a configuration, or bare metal code.
Its emulation setup turns the firmware folder into an emulated one, with scripts, debug configuration and a Lab
project.

---
# Bindings from a pin plan

```bash
embeddyn mechatronics bindings-from-pinplan board.pinplan.json --device device.json
```

```yaml
- signal: mcu.b1
  endpoint: {object: sysbus.gpioPortC, property: gpio, pin: 13, direction: input, invert: true}
```

```text
warning: console_tx (UART_TX on PA2) is a bus signal; bind it in Renode (UART terminal, CAN bridge) instead
```

- GPIO → `gpio_state`, GPIO_IN → `gpio`, PWM → `gpio_duty`, ADC → `adc` in microvolts
- A pin with no Renode mapping is an **error**, not a guess

Note: When the pins are planned, the bindings need not be written by hand. Bindings from pinplan reads the plan and
the device's Renode pin data and writes the GPIO, PWM and ADC bindings. Bus pins are reported, because a UART or a
CAN controller is bound in Renode, not pin by pin. A pin it cannot map is an error, never a guess.

---
# A private library

```text
acme-boards/                      a folder outside embeddyn, usually a git repository
  embeddyn-library.yaml
  boards/<id>/                    board.yaml, photo, firmware
  parts/  designs/  models/*.cs  platforms/*.repl
```

```bash
embeddyn mechatronics library new ~/acme-boards --name "Acme boards" --default
embeddyn mechatronics library put pump_control --library acme-boards
embeddyn mechatronics library check acme-boards --run
```

Note: Company boards do not belong in embeddyn's repository. A private library is a folder of your own, usually a
git repository, with boards, parts, Lab designs and Renode models. embeddyn only remembers where it is, and refuses a
library inside its own checkout. Put copies a board or a whole project in, and check with run loads every board in
Renode.

---
# What --mock does here

- `--mock` replaces every firmware instance by a PI stand-in on `firmware.*` signals
- A board has **no such signals**: no LED, no console, every check fails
- So this project says `mock: false` and `skip_unless: EMBEDDYN_LECTURE_RENODE`
- Pins are only right when the **real** firmware drives them

Note: Mock mode replaces every firmware instance with a small PI controller on fixed firmware signal names. A board
has none of those, so under mock the LED never lights and every check fails. Pins can only be checked against the
real firmware, so this lecture's projects run with real Renode, and their tests only when the lecture's Renode variable
is set.

---
# Homework

**Find the real pins** — `examples/lectures/07-boards-pins/homework/`

- The NUCLEO's two bindings were written from a quick look: **"LD2 is D13"** and **"B1 gives 1 when pressed"**
- Both are wrong: the LED never lights, the button acts backwards
- Find LD2's port pin and B1's polarity; `verify --check scenarios` must pass

Note: Your homework is the same board with two bindings written from a quick look. The LED was bound to D13, and the
button as if pressing gave a one. Both are wrong: the bench never sees the LED, and the button works backwards. Find
the LED's real port pin and the button's polarity, in the board's documents or in the Lab, and make every check pass.

---
# Summary

- A board is a chip plus **which pin drives which part, which way round**
- **Dev boards** come ready; your own board is a **board.yaml**, made five ways
- The **Pins** workspace plans pins; `bindings-from-pinplan` writes the bindings
- Keep company boards in a **private library**
- Next: **Lecture 8 — electronics with ngspice**

Note: To sum up. A board is a chip plus the knowledge of which pin drives which part, and which way round. Dev boards
come ready, your own board is a board dot yaml, and the Pins workspace plans the pins and writes the bindings. Company
boards go into a private library. Next time: the electronics, with ngspice.
