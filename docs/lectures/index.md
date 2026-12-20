# Lecture series: mechatronics co-simulation with embeddyn

Twelve lectures, from the first co-simulation to a verified, tuned and deployed design. Each lecture has:

- **slides** — HTML (arrow keys, `N` for the speaker's notes, `?print` for paper) and PDF;
- a **video** — the slides with the notes spoken, subtitles and a chapter per slide;
- an **example project** in `examples/lectures/NN-…/` that the lecture walks through;
- a **homework** in `examples/lectures/NN-…/homework/`: a task (`README.md`), a starter project whose scenario
  checks fail, and an instructor's solution in `homework/solution/` whose checks pass.

The series is for engineers and students who know a little control and embedded C. Lectures 1–4 and 12 need only
the Python package; the others use Renode, ngspice, MuJoCo or the FPGA tools. Lectures 6, 8 and 9 are also graded
with `--mock` (built-in stand-ins) where the tool is missing; 5, 7 and 11 need their tool, and their checks run when
`EMBEDDYN_LECTURE_RENODE` or `EMBEDDYN_LECTURE_FPGA` is set.

| # | Lecture | Example | Homework | Needs |
|---|---|---|---|---|
| 1 | [Co-simulation and the Lab](01-cosimulation/index.md) | a fan's speed loop | a fan with a slow tachometer | nothing |
| 2 | [Python plants](02-python-plants/index.md) | a belt axis from your own plant module | a rubber end-stop buffer that only pushes | nothing |
| 3 | [Motors and actuators](03-motors/index.md) | DC, BLDC, PMSM and induction motors on one bench | soft-start an induction motor with a V/f ramp | nothing |
| 4 | [Control design](04-control/index.md) | an IMC-tuned PID speed loop | replace an LQR with integral action | nothing |
| 5 | [Firmware in the loop](05-firmware-in-the-loop/index.md) | an RC servo on STM32L476 firmware | an ADC scale and a fault LED pin | Renode, Arm GCC |
| 6 | [Sensors, encoders and buses](06-sensors-buses/index.md) | speed from an encoder in the firmware | an 11-pulse encoder: count or time the pulses | Renode (or `--mock`) |
| 7 | [Boards, parts and pins](07-boards-pins/index.md) | a NUCLEO board blinking, its button | a wrong pin binding and a missing invert | Renode |
| 8 | [Electronics with ngspice](08-electronics/index.md) | an H-bridge with current sensing | shunt, gain and scale so the ADC stops clipping | libngspice (or `--mock`) |
| 9 | [Mechanics: MuJoCo and SolidCraft](09-mechanics/index.md) | a MuJoCo turntable | choose the gear ratio | `mujoco` (or `--mock`) |
| 10 | [State machines, HMI and displays](10-states-hmi/index.md) | a toaster oven state machine | add the missing transition | nothing (Renode for the firmware) |
| 11 | [FPGA and HDL co-emulation](11-fpga/index.md) | F28069M + Spartan-6 on SPI | fix the register map of design 1.1 | Renode, Verilator, Yosys |
| 12 | [Verification, tuning and deployment](12-verification/index.md) | a verified fan: energy, golden, tune, tolerance | gains that pass every corner | nothing |

## Part 2: the Lab's workspaces and tools

One lecture per workspace, designer or integrated tool; each also fills in its topic's section in the
[Lab reference](../reference/lab.md). The lectures still to come are listed in `tools/lectures/series-2-plan.md`.

| # | Lecture | Example | Homework | Needs |
|---|---|---|---|---|
| 23 | [Firmware RE](23-firmware-re/index.md) | re-demo as ELF, HEX and BIN: facts, symbols, strings, disassembly, findings | 14 facts about an image without source (`check.py`) | `studio` extra |

## Grading a homework

A homework of a project is graded by its scenarios:

```bash
embeddyn mechatronics verify examples/lectures/NN-…/homework/<project>.yaml --check scenarios
```

A homework about a tool that edits a file rather than runs a system (part 2) has a `check.py` instead:

```bash
python examples/lectures/NN-…/homework/check.py examples/lectures/NN-…/homework/answers.yaml
```

Either way the exit status is 0 when every check passes. `tests/lectures/` runs each lecture's example, checks that each starter
fails and that each solution passes, so a change to embeddyn that breaks a lecture is caught.

## Building the slides and videos

```bash
python tools/lectures/slides.py --all --pdf            # slides.html and slides.pdf of every lecture
python tools/lectures/video.py docs/lectures/01-cosimulation --pdf
```

`video.py` draws every slide in a headless Firefox (geckodriver), speaks its `Note:` with Piper or espeak-ng
(`EMBEDDYN_PIPER`, `EMBEDDYN_PIPER_VOICE`, as for the [video tutorials](../embeddyn-tutorial/index.md)) and joins them
with ffmpeg into `video/lecture-NN.mp4` with a `.vtt` beside it. The Lab pictures in the slides come from
`tools/docs/capture_workspaces.py --project … --shot …`, taken in the sandbox of `tools/tutorial_video/sandbox.sh`
so they show no folder of the computer that took them.
