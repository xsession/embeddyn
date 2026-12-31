---
hide:
  - navigation
---

<div class="hero" markdown>

# embeddyn

<p class="lead">Emulate, test and tune a whole embedded system — the real firmware, the electronics around it and the mechanism it moves — in one deterministic co-simulation.</p>

[Get started](getting-started/index.md){ .md-button .md-button--primary }
[Tutorials](tutorials/index.md){ .md-button }
[How it works](theory/index.md){ .md-button }

</div>

![The embeddyn Lab running a firmware-in-the-loop RC-servo bench](images/lab-instruments.png)

## What it does

embeddyn runs each part of a product in the simulator best suited to it and keeps them in lock-step:

| Domain | Simulators | What you get |
|---|---|---|
| **Firmware** | [Renode](https://renode.io) (unmodified ELF on an emulated MCU) | the real control code, its timers, PWM, ADC, GPIO, UART, CAN, SPI and I²C drivers |
| **Electronics** | ngspice (shared library, state kept across steps), Python circuit models, FMUs | switching bridges with real ripple, supply sag, sensor front ends |
| **Mechanics** | MuJoCo multibody, Python ODE plants, FMUs, Webots | gears with backlash, friction, joints, gravity, contacts |
| **Thermal / environment** | Python plants, FMUs, recorded data | winding heating, derating, ambient profiles |

On top of a run it can **measure** (step-response, statistics and energy metrics), **tune** parameters with Nelder–Mead or CMA-ES, compute **yield and Sobol sensitivity** under component tolerances, **estimate** physical parameters from bench recordings, **verify** a model (energy balance, step-size convergence, golden waveforms, scenario matrices), and **inject faults** (stuck, noisy, drifting or dropped-out signals, lost or corrupted UART and CAN frames) to check that the firmware reacts. The **Lab** is a browser GUI with a schematic editor, virtual instruments and a 3-D view on the same project files.

Boards come in from KiCad, CubeMX, [photos](guides/pcb-photo.md) or [Gerber and assembly files](guides/pcb-files.md),
or are [drawn by hand](guides/your-own-board.md); they run their firmware with their LEDs, buttons and displays live, in
2-D and as the exact 3-D board. [The 1000 most popular parts](reference/popular-parts.md) list says which
microcontrollers, sensors, displays and actuators embeddyn emulates, and [what was added](reference/parts-added.md)
from it and how each part is proven.

![One project file, every domain in step, one run to analyse](diagrams/overview.drawio.svg)

## Where to start

Pick the line that sounds like you. Each one is a path with a first step you can do today.

| You are… | Start with | Then |
|---|---|---|
| new to embeddyn | [Your first simulation](getting-started/first-simulation.md) (10 minutes, nothing to install) | [the learning path](tutorials/index.md) |
| a firmware engineer | [Tutorial 4: firmware in the loop](tutorials/rc-servo-firmware.md) | [debug it with cortex-debug](guides/debug-firmware-cortex-debug.md) |
| a control or mechatronics engineer | [Tutorial 1: DC motor speed loop](tutorials/dc-motor.md) | [tuning](tutorials/tuning.md), [tolerances](tutorials/tolerance.md) |
| an electronics engineer | [Build a circuit on a breadboard](guides/breadboard.md) | [your own board in the Lab](guides/your-own-board.md) |
| a student or a teacher | [the lecture series](lectures/index.md) | the homework of each lecture |
| someone who prefers to watch | [the machines at work](machines/index.md) and [the video tutorials](embeddyn-tutorial/index.md) | [the Lab, tab by tab](lab/index.md) |

All paths, with what each one needs, are on [Choose your learning path](getting-started/learning-paths.md).

## The documentation at a glance

<div class="grid cards" markdown>

- :material-rocket-launch: **[Start here](getting-started/index.md)** — install, run the first example, learn the five ideas everything else builds on, and a glossary.
- :material-school: **[Learn](tutorials/index.md)** — fourteen tutorials in four stages, video tutorials, and a lecture series with slides, videos and homework.
- :material-monitor-dashboard: **[The Lab](lab/index.md)** — one page for each of the twenty-eight tabs of the browser workbench.
- :material-robot-industrial: **[Machines](machines/index.md)** — a robot cat, a 3-D printer and a laser cutter at work, on video, and how to run them.
- :material-tools: **[How-to guides](guides/index.md)** — recipes by topic: models, firmware, boards, circuits, FPGA, existing products, scale.
- :material-cog-outline: **[How it works](theory/index.md)** — the master algorithm, the adapters and the analysis methods, with the equations.
- :material-book-open-variant: **[Reference](reference/index.md)** — every project-file key, command, adapter option and emulated part.
- :material-puzzle: **[Tools](tools/index.md)** — the integrated tools, each with its own manual from its own repository.
- :material-view-dashboard: **[Platform](user/README.md)** — installing for a team, deployment, security, RF / EMC, distributed runs, HIL and digital twin.
- :material-source-branch: **[Project](project/index.md)** — roadmap, contributing, architecture and design records.

</div>

## A taste

```bash
embeddyn mechatronics run examples/mechatronics/dc-motor.yaml --mock -o dc-motor.csv
```

![DC motor speed loop](images/tutorial-dc-motor.png)

Every figure in this documentation is produced from a real run of the examples in `examples/mechatronics/` by `tools/docs/make_figures.py`; see [Rebuild these docs and figures](guides/docs.md).

!!! warning "Engineering simulator, not a safety case"
    embeddyn helps you find problems early and tune before hardware exists. Validate models against measurements before
    using results for thermal, current, force, lifetime or human-safety decisions.
