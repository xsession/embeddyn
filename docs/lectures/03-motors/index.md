# Lecture 3 — Motors and actuators

Six kinds of motor and the drives they are made for, their presets, encoders on their shafts, and actuators made from
datasheet values.

<video controls preload="metadata" width="100%" src="video/lecture-03.mp4">
  <track kind="subtitles" srclang="en" label="English" src="video/lecture-03.vtt" default>
</video>

**Slides:** [HTML](slides.html) (arrow keys, `N` shows the notes) · [PDF](slides.pdf) ·
[source](https://github.com/xsession/embeddyn/blob/main/docs/lectures/03-motors/slides.md)

## You will learn

- the motors of `embeddyn/mechatronics/motors.py`: **brushed DC**, **synchronous (PMSM)**, **BLDC**, **induction**,
  **vibration** (ERM, LRA) and **ultrasonic**, their equations and parameters in SI;
- what drives each (`drive`: a duty, inverter duties, dq voltages, current references, the grid, a V/f frequency) and
  how the part's pins follow it;
- the **presets** of common sizes and the substep each kind needs;
- how an **encoder** part reads a shaft, lightly;
- how the **+ Actuator** designer makes a motor from its datasheet values.

**Needs:** the Python package only ([installation](../../getting-started/installation.md)).

## Example: four motors on one bench

`examples/lectures/03-motors/motor-bench.yaml` — a 385 DC motor on a duty, a 42 mm BLDC on a six-step duty, a 400 W
PMSM on its q voltage (60 V) and a 0.75 kW induction motor on line. One step switches them all on at 20 ms, one load
step at 0.35 s loads them all; couplings scale it to each motor's load (`bench.*_load`). A 500-line incremental
encoder reads the DC motor's angle. The macro step is 0.1 ms; each motor takes its own substeps (5 to 20 µs).

```bash
embeddyn mechatronics validate examples/lectures/03-motors/motor-bench.yaml
embeddyn mechatronics run examples/lectures/03-motors/motor-bench.yaml -o bench.csv
embeddyn lab examples/lectures/03-motors/motor-bench.yaml
```

| Motor | `*_free.mean` (no load) | `*_loaded.mean` | `*_current.peak` |
|---|---|---|---|
| DC 385, 12 V | 623 rad/s | 503 rad/s (20 mN·m) | 5.5 A |
| BLDC 42 mm, 24 V | 409 rad/s | 337 rad/s (0.2 N·m) | 28 A (supply) |
| PMSM 400 W, vq = 60 V | 261 rad/s | 206 rad/s (0.5 N·m) | 7.0 A (phase A) |
| induction 0.75 kW, on line | 1496 rpm | 1461 rpm (3 N·m) | 11.5 A (phase A) |

The induction motor passes 1350 rpm at 0.060 s (`induction_up.time`), 40 ms after it is switched on; its phase
current under the 3 N·m load is 2.1 A peak. The encoder's speed estimate under load is 503.27 rad/s, as the shaft's.

The loads are parameters, so you can try others without editing the file:

```bash
embeddyn mechatronics run examples/lectures/03-motors/motor-bench.yaml \
  --parameter-overrides '{"bench.induction_load": 5.0, "pmsm.vq": 100.0}'
```

## Homework: a soft start for the conveyor

`examples/lectures/03-motors/homework/` — the induction motor starts a conveyor of twenty times its inertia and draws
12.4 A on line, twice what the fuse allows. Change its drive to V/f and ramp its frequency so that it starts under 6 A
and reaches 1350 rpm within 1.5 s, with an empty and a full conveyor, until
`embeddyn mechatronics verify … --check scenarios` passes. The task is in the folder's `README.md`; a solution for
instructors is in `homework/solution/`.

## Read more

- [The Lab: motors](../../reference/lab.md#motors) — every kind, drive and preset
- [The Lab: actuators of your own](../../reference/lab.md#actuators-of-your-own) — the **+ Actuator** designer
- [The Lab: Control workspace](../../reference/lab.md#control-workspace) — encoders, and a motor as a plant
- [Theory: mechanics and plants](../../theory/mechanics.md)
- [Tutorial 1: DC motor speed loop](../../tutorials/dc-motor.md)
