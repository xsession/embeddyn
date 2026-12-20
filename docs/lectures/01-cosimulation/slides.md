---
lecture: 1
title: Co-simulation and the Lab
subtitle: Firmware, electronics and mechanics in one loop
intro: >
  Welcome to the first lecture of the series on mechatronics co-simulation with embeddyn. In this lecture you learn
  what co-simulation is, how an embeddyn project file describes it, and how to run and watch one in the Lab.
---
# Why co-simulation?

- A mechatronic product is **firmware + electronics + mechanics**
- Each has its own best tool: an emulator, a circuit simulator, a physics engine
- The interesting questions need **all of them at once**:
  - Does the loop stay stable when the sensor is 3 ms late?
  - How much current does the motor draw when the load arrives?
  - What does the firmware do when the supply sags?

Note: A mechatronic product is firmware, electronics and mechanics working together. Each part has a tool that is
best at it: an emulator runs the real firmware, a circuit simulator solves the electronics, a physics engine moves the
mechanism. But the questions that matter, like stability with a late sensor, or the current when a load arrives,
only have answers when all of them run together. That is co-simulation.

---
# The idea: blocks that share signals

| Block | Domain | Runs in |
|---|---|---|
| set point, load | environment | Python |
| controller | firmware | Python, or real firmware in Renode |
| motor | mechanical | Python, MuJoCo, Webots, an FMU |
| driver, sensor | electrical | Python, ngspice |

- Every **macro step** the master hands each block its inputs and takes its outputs
- Between two exchanges each block integrates its own physics with its own method

Note: embeddyn splits a system into blocks. Each block belongs to a domain, firmware, electrical, mechanical or
environment, and runs in its own simulator. The master algorithm exchanges signals between the blocks once every
macro step. Between two exchanges, each block integrates its own equations, with whatever method suits it.

---
# The project file

```yaml
name: lecture-01-fan-speed
step_seconds: 0.0005        # the macro step
duration_seconds: 0.8
instances:
  controller:
    domain: firmware
    model: embeddyn.mechatronics.plants:PIController
    options:
      backend: python
      parameters: {kp: "@ctl.kp", ki: "@ctl.ki"}
      inputs: {target: setpoint.value, measured: controller.measured}
      outputs: {command: controller.duty}
```

Note: Everything is in one YAML project file. It names the macro step and the duration, then the instances. An
instance has a domain, a model, and a backend. Its inputs and outputs map the model's ports to named signals. The
parameters can be numbers, or references to the project's parameters block, written with an at sign.

---
# Signals and couplings

```yaml
signals:
  motor.speed: {domain: mechanical, unit: rad/s, initial: 0.0}
couplings:
  - {source: motor.speed, target: controller.measured, delay_steps: 1}
```

- A **signal** has a domain, a unit and an initial value
- A **coupling** copies one signal to another: `gain`, `offset`, `min`/`max`, `deadband`, `delay_steps`
- `delay_steps: 1` — the controller sees the speed one macro step late, as a sampled measurement does

Note: Signals carry a unit and an initial value. A coupling connects a source signal to a target signal, and can
scale, offset, clamp or delay it. The delay is the important one. A real controller never sees the present value of
its sensor. Here the speed arrives one macro step late, and in the homework you will see what a longer delay does.

---
# Choosing the macro step

- Fast enough for the **fastest exchange** that matters: PWM updates, sampling, sensor delay
- Not limited by the stiffest equation inside a block:
  - a block may take **sub-steps** (`max_step`)
  - a motor's coil (L/R of microseconds) is stepped **exactly** inside the model
- Check it: `verify --check convergence` halves the step and compares

Note: How big should the macro step be? It must resolve the fastest interaction between blocks, such as the control
period or a sensor delay. It does not have to resolve the stiffest equation inside a block. A block can take smaller
sub-steps, and the motor models even step their coil current exactly. The convergence check halves the step and tells
you whether the result changes.

---
# Running it

```bash
embeddyn mechatronics validate examples/lectures/01-cosimulation/fan-speed.yaml
embeddyn mechatronics run      examples/lectures/01-cosimulation/fan-speed.yaml -o fan.csv
```

- `validate`: units, signal names, couplings, references
- `run`: a run directory with the project, the samples and `metrics.json`; `-o` also writes a CSV
- `--mock`: built-in stand-ins for Renode, ngspice and the physics engines

Note: Two commands get you started. Validate checks the file: units, signal names and references. Run executes it,
writes a run directory with the samples and the metrics, and with minus o a CSV file. With the mock flag, projects
that need Renode, ngspice or a physics engine use built-in stand-ins, so every example runs on any computer.

---
# The Lab

![The fan in the Lab: schematic, inspector, scope and multimeter](lab.png)

`embeddyn lab examples/lectures/01-cosimulation/fan-speed.yaml`

Note: The Lab is the same project file as a schematic in the browser. Blocks are parts, signals are wires. Green
wires become instance inputs, blue ones couplings, and dashed orange ones are probes, which observe without changing
anything. Instruments such as the scope and the multimeter sit in the dock at the bottom.

---
# Instruments, replay and data

- **Oscilloscope**: four channels, roll or trigger; **multimeter**: value, mean, RMS
- **Gauge**, **logic analyser**, **slider** and **switch** sources for live input
- **Replay**: drag the cursor back through the run; **CSV**: export what you see
- **Metrics** tab: the project's metrics after each run

![Split view: schematic and 3-D](../../images/lab-split.png)

Note: The instruments behave like their bench counterparts. The scope rolls or triggers, the multimeter shows value,
mean and RMS. Sliders and switches change inputs while the run goes on. After a run, the replay cursor walks back
through time, and the metrics tab shows the numbers the project asked for.

---
# Metrics

```yaml
metrics:
  speed:   {type: step_response, signal: motor.speed, target: 400.0, start: 0.05, end: 0.5}
  dip:     {type: stats, signal: motor.speed, start: 0.5, end: 0.8}
  energy:  {type: integral, signal: motor.power}
```

| Type | Gives |
|---|---|
| `step_response` | rise and settling time, overshoot, final value, IAE/ISE/ITAE |
| `stats` | peak, RMS, mean, min, max |
| `integral` | the time integral (power → energy) |
| `threshold` | first crossing time and delay |

Note: Metrics turn a run into numbers. A step response gives rise time, settling time, overshoot and the final value.
Stats give peak, RMS, mean, minimum and maximum. Integral turns power into energy. Each metric can look at a window of
the run, with start and end.

---
# The example: a fan's speed loop

| Metric | Value |
|---|---|
| settling time (±2 %) | 0.21 s |
| overshoot | 0 % |
| speed under 20 mN·m load | ≥ 352 rad/s |
| current peak | 4.5 A |

- PI gains `kp = 0.002`, `ki = 0.05`; duty 0..1 of 12 V
- 385-size DC motor: 6000 rpm, 6 A stall

Note: The lecture's example is a fan. A step set point asks for four hundred radians per second, a PI controller
drives the duty, and a 385 size DC motor turns. After half a second a load arrives. With these gentle gains the speed
settles in about a fifth of a second without overshoot, and drops to about three hundred and fifty under the load.

---
# Scenarios: the checks that pass or fail

```yaml
verification:
  scenarios:
    - name: nominal
      expect: [{metric: speed.overshoot, max: 5.0}, {metric: current.peak, max: 6.0}]
    - name: low-battery
      parameters: {motor.voltage: 10.5}
      expect: [{metric: speed.settling_time, max: 0.12}]
```

`embeddyn mechatronics verify fan-speed-homework.yaml --check scenarios` → exit status 0 or 1

Note: A scenario is a named run with its own parameters or signal values, and a list of expectations on the
metrics. Verify runs them all and exits with status one when one fails, so it fits a continuous integration job.
Every homework in this series is graded this way.

---
# Homework

**A fan with a slow tachometer** — `examples/lectures/01-cosimulation/homework/`

- The speed now arrives **6 macro steps (3 ms)** late
- Tune `ctl.kp`, `ctl.ki` until `verify --check scenarios` passes
- Explain why the dip under load cannot get much better than 350 rad/s

Note: Your homework is the same fan with a slow tachometer: the controller sees the speed three milliseconds late.
Tune the two gains until every scenario passes, and explain why no gain brings the dip under load much above three
hundred and fifty radians per second.

---
# Summary

- A project = **instances** (blocks) + **signals** + **couplings**, exchanged every **macro step**
- Delays are explicit, and they matter
- `validate`, `run`, `verify` on the command line; the **Lab** to build, run and watch
- Next: **Lecture 2 — Python plants**: write your own block

Note: To sum up: a project is instances, signals and couplings, exchanged every macro step. Delays are explicit and
they matter. You validate, run and verify from the command line, and build and watch in the Lab. In the next lecture
you write your own block, a Python plant.
