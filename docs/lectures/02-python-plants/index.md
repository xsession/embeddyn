# Lecture 2 — Python plants

Writing your own block: a plant's equations as a Python class, how the adapter steps it, the plant's own step for
its stiff parts, and the same class as an FMU.

<video controls preload="metadata" width="100%" src="video/lecture-02.mp4">
  <track kind="subtitles" srclang="en" label="English" src="video/lecture-02.vtt" default>
</video>

**Slides:** [HTML](slides.html) (arrow keys, `N` shows the notes) · [PDF](slides.pdf) ·
[source](https://github.com/xsession/embeddyn/blob/main/docs/lectures/02-python-plants/slides.md)

## You will learn

- what a **plant** is: `inputs`, `outputs`, `states`, `initial_state`, `derivatives` and `output`, and why the last
  two must be pure functions;
- how a project uses a plant from a file beside it (`plants/belt_axis.py:BeltAxis`), with `@name` parameters;
- how the adapter integrates it in **RK4 substeps** of at most `max_step`, and how to choose it;
- how a plant brings its own step for a stiff part (`integrate`) or caps the substep (`step_limit`);
- the other hooks of the adapter (`advance`, event ports, `port_names`), and how to **export the plant as an FMU**.

**Needs:** the Python package only ([installation](../../getting-started/installation.md)); `fmu-export` also needs
PythonFMU3 and FMPy.

## Example: a belt-driven axis

`examples/lectures/02-python-plants/belt-axis.yaml` — a plant of our own, `plants/belt_axis.py:BeltAxis`: a DC
motor's coil, a 10 mm pulley and a 0.8 kg carriage, the rotor's inertia reflected to it. A PI position loop
(`ctl.kp = 2` duty per metre, `ctl.ki = 0.5`) moves it 0.2 m at 50 ms; a 15 N push arrives at 0.6 s. The macro step
is 1 ms with one substep: the plant's `integrate()` solves the coil (L/R = 0.42 ms) exactly.

```bash
embeddyn mechatronics validate examples/lectures/02-python-plants/belt-axis.yaml
embeddyn mechatronics run examples/lectures/02-python-plants/belt-axis.yaml -o axis.csv
embeddyn lab examples/lectures/02-python-plants/belt-axis.yaml
```

| Metric | Value |
|---|---|
| `move.settling_time` (±2 % of 0.2 m) | 0.30 s |
| `move.overshoot` | 0.5 % |
| `push.min` (position under the 15 N push) | 0.139 m |
| `current.peak` | 7.7 A |
| `energy.integral` | 5.0 J |

The carriage's mass is a project parameter; the `heavy-carriage` scenario sets 2 kg and overshoots 12 %:

```bash
embeddyn mechatronics run examples/lectures/02-python-plants/belt-axis.yaml --parameter-overrides '{"axis.mass": 2.0}'
```

What the plant's own step buys, at the same 1 ms macro step:

| Stepping | `current.peak` |
|---|---|
| RK4, 100 substeps of 10 µs (the reference) | 7.73 A |
| RK4, one substep | 6.93 A |
| `integrate()`, one substep | 7.70 A |
| RK4, one substep, with a 0.2 mH coil | stops: *state diverged at t=0.255* |

And the same class as an FMU:

```bash
embeddyn mechatronics fmu-export examples/lectures/02-python-plants/plants/belt_axis.py:BeltAxis -o dist/ --max-step 0.001
embeddyn mechatronics fmu-check dist/BeltAxis.fmu
```

With `backend: fmu` and `model: dist/BeltAxis.fmu` in place of the python instance, every metric above comes out the
same to the last digit.

## Homework: the axis homes into its buffer

`examples/lectures/02-python-plants/homework/` — the axis drives past the end of its travel (0.25 m) into a rubber
buffer that the starter plant does not have yet. Write the buffer's force, the `at_stop` output and the `step_limit`
the stiff buffer needs, until `embeddyn mechatronics verify … --check scenarios` passes. The task is in the folder's
`README.md`; a solution for instructors is in `homework/solution/`.

## Read more

- [Write a Python plant](../../guides/python-plant.md) — the lead-screw example, choosing `max_step`
- [Theory: mechanics and plants](../../theory/mechanics.md) and [FMI co-simulation](../../theory/fmi.md)
- [The Lab: motors](../../reference/lab.md#motors) — `integrate` and `step_limit` in the built-in motors
- [Tutorial 6: instances and FMUs](../../tutorials/instances-and-fmus.md)
- [CLI reference: `fmu-export`](../../reference/cli.md#fmu-export)
