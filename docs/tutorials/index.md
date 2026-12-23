# Learn: tutorials

Each tutorial adds **one** capability, on an example that ships in the repository. You type the commands, you see the
result, and at the end you change something yourself. Run the commands from the embeddyn root. Every figure was
produced by exactly the commands shown.

![The learning path: four stages](../diagrams/learning-path.drawio.svg)

!!! tip "How to use a tutorial"
    1. Read the **Goal** and check **You need**.
    2. Do every step; do not only read. Compare your output with the one printed.
    3. Do at least one item of **Try it yourself**. Changing a working example is where the learning happens.
    4. When a word is unclear, look it up in the [glossary](../getting-started/glossary.md).

## Stage 1 · Foundations

Nothing to install beyond the Python package. Do these first, in this order.

| # | Tutorial | You learn | Time (about) |
|---|---|---|---|
| – | [Your first simulation](../getting-started/first-simulation.md) | validate, run, plot, read the run folder | 10 min |
| 1 | [DC motor speed loop](dc-motor.md) | signals, couplings, delays, metrics, run outputs | 30 min |
| 6 | [Several instances and FMUs](instances-and-fmus.md) | two motors on one bus, two rates, FMU import and export | 30 min |
| 11 | [Building and running in the Lab](lab.md) | the GUI: parts, wires, instruments, 3-D, replay | 30 min |

## Stage 2 · Real simulators

Replace the built-in models with the real tools, one domain at a time. Each tutorial stands alone after stage 1.

| # | Tutorial | You learn | Needs |
|---|---|---|---|
| 2 | [A switching bridge in ngspice](ngspice.md) | electrical detail without touching the rest | libngspice |
| 3 | [A robot arm in MuJoCo](mujoco-arm.md) | named instances, Python plants, multibody physics | `mujoco` |
| 4 | [Firmware in the loop: RC servo](rc-servo-firmware.md) | Renode, bindings, PWM capture, ADC, a fault | Renode, Arm GCC |
| 5 | [Arm joint with SPI and I²C sensors](arm-joint-sensors.md) | encoders, SPI device models, sensor feeds, thermal derating | Renode ≥ 1.17, `mujoco` |

## Stage 3 · Engineering with runs

A run is an experiment. These tutorials put a loop around it. All run without any simulator.

| # | Tutorial | The question it answers |
|---|---|---|
| 7 | [Tuning controller gains](tuning.md) | which gains are best for my written-down objective? |
| 8 | [Tolerances and yield](tolerance.md) | how many production units will meet the specification, and which part is to blame? |
| 9 | [Estimating parameters from a bench test](estimation.md) | what are the real values of my motor, and how sure am I? |
| 10 | [Verifying a model](verification.md) | can I trust this model, and will I notice when a change breaks it? |

## Stage 4 · Your own hardware

| # | Tutorial | You learn | Needs |
|---|---|---|---|
| 12 | [Adding a new MCU to the Lab](add_new_mcu.md) | Renode platforms, dev-board parts, demo firmware | Arm GCC (Renode to run) |
| 13 | [From pinout to debugger: LP-MSPM0C1104](mspm0c1104-pinout-debug.md) | pin configurator, DriverLib project, emulation setup, cortex-debug | MSPM0 SDK, Arm GCC with gdb, Renode, VS Code |
| 14 | [An RF filter from specification to copper](rf-filter.md) | goals, optimise, yield, export of an RF design | the `rf` extra |

After stage 4 the [how-to guides](../guides/index.md) take over: your own board, your company's library, an existing
product.

## Prefer to watch?

<figure class="video" markdown="span">
<video controls preload="metadata" poster="../embeddyn-tutorial/images/embeddyn-zero-to-hero-1-install-and-lab-poster.png">
<source src="../embeddyn-tutorial/video/embeddyn-zero-to-hero-1-install-and-lab.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="../embeddyn-tutorial/video/embeddyn-zero-to-hero-1-install-and-lab.vtt">
</video>
<figcaption>Zero to hero, part 1: install embeddyn and tour the Lab (5 min)</figcaption>
</figure>

The [video tutorials](../embeddyn-tutorial/index.md) are eight recorded Lab sessions with chapters and subtitles:
five "zero to hero" parts from installing to your own board and chip, a motor drive from firmware to instruments,
a UART network of 124 microcontrollers, and an FPGA beside a microcontroller.

## Prefer a course?

The [lecture series](../lectures/index.md) has twelve lectures, each with slides, a narrated video, an example
project and a homework that is graded by a command. It suits a class or a self-study group.

| If you finished… | The matching lecture goes deeper |
|---|---|
| tutorial 1 | [1 · Co-simulation and the Lab](../lectures/01-cosimulation/index.md), [2 · Python plants](../lectures/02-python-plants/index.md) |
| tutorials 4 and 5 | [5 · Firmware in the loop](../lectures/05-firmware-in-the-loop/index.md), [6 · Sensors, encoders and buses](../lectures/06-sensors-buses/index.md) |
| tutorial 2 | [8 · Electronics with ngspice](../lectures/08-electronics/index.md) |
| tutorial 3 | [9 · Mechanics: MuJoCo and SolidCraft](../lectures/09-mechanics/index.md) |
| tutorials 7 to 10 | [4 · Control design](../lectures/04-control/index.md), [12 · Verification, tuning and deployment](../lectures/12-verification/index.md) |
| tutorials 12 and 13 | [7 · Boards, parts and pins](../lectures/07-boards-pins/index.md) |
