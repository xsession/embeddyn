# Lecture 4 — Control design

From a plant to a sampled controller: the Control workspace, PID with IMC tuning, LQR, LQI and pole placement with a
Kalman estimator, margins, identified motors, the design in a project, and the design as code.

<video controls preload="metadata" width="100%" src="video/lecture-04.mp4">
  <track kind="subtitles" srclang="en" label="English" src="video/lecture-04.vtt" default>
</video>

**Slides:** [HTML](slides.html) (arrow keys, `N` shows the notes) · [PDF](slides.pdf) ·
[source](https://github.com/xsession/embeddyn/blob/main/docs/lectures/04-control/slides.md)

## You will learn

- how the **Control workspace** (`embeddyn/mechatronics/controlkit.py`) takes a plant — a template, a transfer
  function, a state space, a motor preset — and makes it discrete at the sample time;
- how to design a **PID** with **IMC** tuning, and **LQR**, **LQI** and **pole placement** with a Kalman estimator;
- how to read the **margins** and the **poles**;
- how a BLDC or induction motor is **identified** at an operating point;
- how a design runs in a project as a `plants.DiscreteController`, and how it is exported as **Rust, TypeScript
  or C**.

**Needs:** the Python package only ([installation](../../getting-started/installation.md)).

## Example: the fan motor with a designed PID

`examples/lectures/04-control/dc-speed-pid.yaml` — the 385 DC motor of lecture 1 (`motors:DCMotor`, the
`dc_385_12v` preset), with a controller designed in the Control workspace: plant *From a motor* `dc_385_12v`,
Ts = 1 ms, zero-order hold, PID tuned by IMC (moderate): Kp = 0.0361 V·s/rad, Ki = 4.07 V/rad, Kd = 5.5·10⁻⁶ V·s²/rad,
a phase margin of 81°. The design is a `DiscreteController` whose command is volts; a coupling with
`gain: "1/@motor.voltage"` turns it into the H-bridge's duty. A 20 mN·m load arrives at 0.3 s.

```bash
embeddyn mechatronics validate examples/lectures/04-control/dc-speed-pid.yaml
embeddyn mechatronics run examples/lectures/04-control/dc-speed-pid.yaml -o speed.csv
embeddyn lab examples/lectures/04-control/dc-speed-pid.yaml
```

| Metric | Control workspace (step test) | Co-simulation |
|---|---|---|
| `speed.rise_time` | 13 ms | 13.2 ms |
| `speed.settling_time` (±2 % of 400 rad/s) | 25 ms | 26.1 ms |
| `speed.overshoot` | 0 % | 0 % |
| `loaded.min` (speed under 20 mN·m) | | 366 rad/s |
| `held.mean` (0.5–0.6 s, loaded) | | 400.0 rad/s |
| `current.peak` | | 5.5 A |

The same motor with lecture 1's hand-tuned PI took 0.21 s to settle and dipped to 352 rad/s.

To design without the Lab, call the kit from Python; this prints the design's step metrics and margins:

```python
from embeddyn.mechatronics import controlkit
r = controlkit.analyse({"plant": {"motor": "dc_385_12v"}, "sample_time": 0.001,
                        "controller": {"kind": "pid", "tune": "moderate"},
                        "test": {"duration": 0.4, "reference": 400.0}})
print(r["step"]["metrics"], r["loop"]["phase_margin"], r["controller"]["gains"])
```

The identified plants of the slides, from `controlkit.from_motor`:

| Preset, operating point | Speed | Gain | ωn | ζ | Fit error |
|---|---|---|---|---|---|
| `bldc_42mm_24v`, duty 0.5 | 1950 rpm | 17.1 rad/s per V | 449 rad/s | 1.57 | 0.2 % |
| `induction_0_75kw_4p_400v`, 50 Hz | 1496 rpm | 3.12 rad/s per Hz | 157 rad/s | 0.097 | 2.0 % |

## Homework: a loop that holds its speed

`examples/lectures/04-control/homework/` — the same motor with an LQR design that is perfect in the workspace's step
test and 31 rad/s low under load in the co-simulation. Design a controller that holds 400 rad/s under load, on a
10.5 V battery and under 30 mN·m, and dips no lower than 370 rad/s when the load arrives (the lecture's PID dips to
366), put its matrices into the `DiscreteController`, and explain why the LQR could not, until
`embeddyn mechatronics verify … --check scenarios` passes. The task is in the folder's `README.md`; a solution
for instructors is in `homework/solution/`.

## Read more

- [The Lab: Control workspace](../../reference/lab.md#control-workspace) — plants, controllers, encoders, saving and
  code
- [The Lab: motors](../../reference/lab.md#motors) — the presets the workspace takes as plants
- [Tutorial 7: tuning controller gains](../../tutorials/tuning.md) — the other way: tuning gains by optimisation
- [Theory: metrics](../../theory/metrics.md) and [verification](../../theory/verification.md)
