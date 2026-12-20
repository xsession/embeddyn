# Lecture 1 — Co-simulation and the Lab

Firmware, electronics and mechanics in one loop: what co-simulation is, how a project file describes it, and how to
run, watch and check one.

<video controls preload="metadata" width="100%" src="video/lecture-01.mp4">
  <track kind="subtitles" srclang="en" label="English" src="video/lecture-01.vtt" default>
</video>

**Slides:** [HTML](slides.html) (arrow keys, `N` shows the notes) · [PDF](slides.pdf) ·
[source](https://github.com/xsession/embeddyn/blob/main/docs/lectures/01-cosimulation/slides.md)

## You will learn

- how embeddyn splits a system into **instances** that exchange **signals** every **macro step**;
- how **couplings** scale, clamp and **delay** a signal, and why the delay matters;
- how to choose the macro step and check it;
- how to `validate`, `run` and `verify` a project, and how to build and watch it in the **Lab**;
- how **metrics** and **scenarios** turn a run into numbers that pass or fail.

**Needs:** the Python package only ([installation](../../getting-started/installation.md)).

## Example: a fan's speed loop

`examples/lectures/01-cosimulation/fan-speed.yaml` — a step set point, a PI controller and a 385-size DC motor
(`embeddyn.mechatronics.motors:DCMotor`), with a load that arrives at 0.5 s. The controller reads the speed one macro
step (0.5 ms) late.

```bash
embeddyn mechatronics validate examples/lectures/01-cosimulation/fan-speed.yaml
embeddyn mechatronics run examples/lectures/01-cosimulation/fan-speed.yaml -o fan.csv
embeddyn lab examples/lectures/01-cosimulation/fan-speed.yaml
```

| Metric | Value |
|---|---|
| `speed.settling_time` (±2 % of 400 rad/s) | 0.21 s |
| `speed.overshoot` | 0 % |
| `dip.min` (speed under 20 mN·m) | 352 rad/s |
| `current.peak` | 4.5 A |

The gains are parameters (`ctl.kp`, `ctl.ki`), so you can try others without editing the file:

```bash
embeddyn mechatronics run examples/lectures/01-cosimulation/fan-speed.yaml \
  --parameter-overrides '{"ctl.kp": 0.004, "ctl.ki": 0.2}'
```

## Homework: a fan with a slow tachometer

`examples/lectures/01-cosimulation/homework/` — the speed reaches the controller 3 ms late. Tune the gains until
`embeddyn mechatronics verify … --check scenarios` passes, and explain why the dip under load stays near 350 rad/s.
The task is in the folder's `README.md`; a solution for instructors is in `homework/solution/`.

## Read more

- [Core concepts](../../getting-started/concepts.md) — signals, couplings, instances and the macro step
- [Theory: the master algorithm](../../theory/master-algorithm.md) and [metrics](../../theory/metrics.md)
- [The Lab](../../reference/lab.md) — every part, wire and instrument
- [Tutorial 1: DC motor speed loop](../../tutorials/dc-motor.md) and [Tutorial 11: the Lab](../../tutorials/lab.md)
