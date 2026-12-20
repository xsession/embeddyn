---
lecture: 2
title: Python plants
subtitle: Writing your own block
intro: >
  Welcome to the second lecture of the series on mechatronics co-simulation with embeddyn. In this lecture you write
  a block of your own: a Python plant with its equations, its own way of stepping, and an FMU made from it.
---
# Why write your own plant?

- The built-in blocks cover motors, drivetrains, servos, encoders, sources
- Your machine has its own mechanics: a belt, a lead screw, a valve, a buffer
- A **Python plant** is the quickest way to put its equations into a project
- The same class runs in the Lab, in `verify`, in tuning, and as an **FMU** in other tools

Note: The built-in blocks cover the common parts: motors, drivetrains, servos and encoders. Your machine, though, has
its own mechanics: a belt, a lead screw, a valve or a rubber buffer. A Python plant is the quickest way to bring those
equations into a project. You write one small class, and the same class runs in the Lab, in the verify command, in
tuning, and packed as an FMU in other tools.

---
# A plant is a class

```python
class BeltAxis:
    inputs = ("duty", "force")                    # read every macro step, held over it
    outputs = ("position", "velocity", "current", "voltage", "motor_force", "power")
    states = ("current", "position", "velocity")

    def __init__(self, voltage=24.0, resistance=1.2, ...): ...   # the parameters, with defaults
    def initial_state(self): return [0.0, 0.0, 0.0]
    def derivatives(self, t, x, u): ...           # dx/dt, u a dict of the inputs
    def output(self, t, x, u): ...                # a dict of the outputs
```

Note: A plant is any class with three name lists and three methods. The inputs are read every macro step and held
constant over it. The outputs are written at the end of the step. The states are the vector the adapter integrates.
The constructor's arguments are the parameters, each with a default. Initial state gives the starting vector,
derivatives gives its rate of change, and output turns the state into the output values.

---
# The example: a belt-driven axis

<!-- .two -->

```text
L di/dt = duty·V − R i − kf v
m dv/dt = kf i − b v − Fc tanh(v/v0) − F
kf = kt / r,   m = m_carriage + J / r²
```

- A DC motor turns a pulley of 10 mm radius; a toothed belt pulls the carriage
- The rotor's inertia **reflected** to the carriage: 0.8 kg + 0.1 kg
- Dry friction smoothed with `tanh`: RK4 has no event detection
- `examples/lectures/02-python-plants/plants/belt_axis.py`

Note: The lecture's plant is a belt-driven linear axis. A DC motor turns a pulley of ten millimetres radius, and a
toothed belt pulls the carriage. The belt is stiff, so motor and carriage move as one body, with the rotor's inertia
reflected to the carriage. The coil's current, the position and the velocity are the states. Dry friction is
smoothed with a hyperbolic tangent, because the integrator does not detect events.

---
# Rules for derivatives and output

- **Pure functions** of `(t, x, u)`: no hidden state
  - RK4 calls `derivatives` four times a substep, at trial states
  - a checkpoint saves only `x` and the time
- Read inputs with a default: `u.get("force", 0.0)`; an unwired input is missing
- Standard library only, if you want to export it as an FMU
- Smooth what switches: `tanh` friction, stiff springs for stops

Note: Derivatives and output must be pure functions of time, state and inputs. The integrator calls derivatives four
times a substep, at trial states that are thrown away, and a checkpoint saves only the state vector and the time. So
anything kept on the side would go wrong. Read every input with a default, because an input that is not wired is
missing. Use only the standard library if you want to export an FMU, and smooth whatever switches.

---
# Using it in a project

```yaml
axis:
  domain: mechanical
  model: plants/belt_axis.py:BeltAxis        # a file relative to the project, or package.module:Class
  options:
    backend: python
    max_step: 0.001
    parameters: {voltage: 24.0, mass: "@axis.mass", ...}   # "@name": a project parameter
    inputs: {duty: controller.duty, force: push.value}
    outputs: {position: axis.position, velocity: axis.velocity, current: axis.current}
```

- An input or output the class does not have: the run refuses to start
- Scenarios override `axis.mass`: the heavy carriage overshoots 12 % instead of 0.5 %

Note: In the project the model names the file, relative to the project file, and the class after a colon. A package
module works too. The parameters go to the constructor, and a value written with an at sign comes from the project's
parameters block, so a scenario can change it. Inputs and outputs map the class's names to signals. A name the class
does not have stops the run before it starts.

---
# Substeps: max_step

- The adapter integrates with **RK4** in substeps between two exchanges
- `max_step` caps the substep; the default is a tenth of the macro step
- Substeps a macro step = ⌈macro step / max_step⌉; inputs are held over all of them
- The fastest mode sets it: RK4 wants about **20 steps a period**
- A state that is not finite stops the run: *state diverged at t=…; reduce max_step*

Note: Between two exchanges the adapter integrates the plant with the classic fourth order Runge Kutta method, in
substeps no longer than max step. When you do not give it, max step is a tenth of the macro step. The inputs stay
constant over all the substeps. The fastest mode of the plant sets the step: about twenty steps a period. If the state
blows up, the run stops and tells you to reduce max step.

---
# A stiff part: the coil and integrate()

| The belt axis at a 1 ms macro step | current peak | result |
|---|---|---|
| RK4, 100 substeps (10 µs) | 7.73 A | the reference |
| RK4, 1 substep | 6.93 A | 10 % low |
| `integrate()`, 1 substep | 7.70 A | 0.4 % low |
| RK4, 1 substep, L = 0.2 mH | | diverges at 0.255 s |

```python
def integrate(self, t, x, h, u):      # replaces the RK4 substep
    x = self._coil(x, u, h / 2)       # the current exactly: towards (V − kf v)/R with L/R
    ...                               # RK4 on the carriage, the current held
    return self._coil(x, u, h / 2)
```

Note: The coil's time constant is less than half a millisecond, far below the mechanics. Plain Runge Kutta with one
substep a millisecond gets the current peak ten percent low, and with a smaller inductance it diverges. A plant may
bring its own step: the integrate method. Ours solves the coil exactly over half a step, steps the carriage, then does
the other half. One substep then gives almost the reference answer.

---
# step_limit: the plant knows its fastest mode

```python
self.step_limit = 2 * math.pi / math.sqrt(k / m) / 20     # seconds
```

- An attribute: the adapter takes `min(max_step, step_limit)`
- The plant computes it from its own parameters, so a user who makes it stiffer cannot break it
- The built-in ultrasonic motor sets 1/25 of its drive's period; the motors' coils use `integrate`
- Both work the same way inside an exported FMU

Note: Some fast modes cannot be solved exactly, such as a stiff end stop. For those a plant sets a step limit
attribute in seconds. The adapter then takes the smaller of max step and the step limit. Because the plant computes
it from its own parameters, someone who makes the spring stiffer cannot break the run. The built-in ultrasonic motor
uses it to resolve its drive's cycles. Exported FMUs honour both hooks.

---
# The axis in the Lab

![The belt axis in the Lab: set point, PI controller, the plant of our own, scope and multimeter](lab.png)

`embeddyn lab examples/lectures/02-python-plants/belt-axis.yaml`

Note: In the Lab a Python plant becomes a part by itself. Its inputs and outputs become pins, and the constructor's
defaults show in the inspector. Here the set point and the push are function generators, the controller is the PI
block from lecture one, and the axis is our class. The scope shows the set point, the position, the duty and the
current.

---
# The example's numbers

| Metric | Value |
|---|---|
| settling time (±2 % of 0.2 m) | 0.30 s |
| overshoot | 0.5 % |
| position under the 15 N push | ≥ 0.139 m |
| current peak | 7.7 A |
| energy | 5.0 J |

- PI on the position: `kp = 2` duty per metre, `ki = 0.5`; a 1 ms macro step, one substep
- The push moves it back 61 mm: the loop is a spring of about 200 N/m

Note: The axis moves two hundred millimetres in about three tenths of a second, with half a percent of overshoot and
a current peak under eight amperes. Then a fifteen newton push arrives and moves it back sixty one millimetres. With
these gentle gains the loop behaves like a spring of about two hundred newtons per metre, and the small integral
needs a long time to bring the carriage back.

---
# More hooks the adapter knows

| Member | What it is for |
|---|---|
| `integrate(t, x, h, u)` | the plant's own substep |
| `step_limit` | the longest substep it allows |
| `advance(t0, t1, u)` | timers between the step's ends: sampled controllers, state machines |
| `event_outputs`, `pop_events()` | event ports out: CAN frames, radio packets |
| `event_inputs`, `receive(t, port, payload)` | event ports in |
| `port_names(parameters)` | the pins the Lab shows for these parameters |

Note: The adapter knows a few more members, all optional. Advance runs discrete events between the step's ends; the
sampled controller of lecture four uses it. Event outputs and inputs carry frames, such as CAN messages, between
instances. And port names lets the Lab show only the pins that a part's parameters use, as the motors of the next
lecture do.

---
# Export it as an FMU

```bash
embeddyn mechatronics fmu-export examples/lectures/02-python-plants/plants/belt_axis.py:BeltAxis \
  -o dist/ --max-step 0.001
embeddyn mechatronics fmu-check dist/BeltAxis.fmu
```

- FMI 3.0 co-simulation (PythonFMU3): inputs, outputs, tunable parameters, the state saved and restored
- `backend: fmu`, `model: dist/BeltAxis.fmu` in the project: **the same metrics to the last digit**
- The importer needs Python 3; the plant must use the standard library only

Note: The same class becomes an FMU with one command. Inputs and outputs become FMU variables, numeric parameters
become tunable, and the state can be saved and restored. The check command validates it and runs it briefly. Put the
FMU into the project with the FMU backend, and every metric comes out the same to the last digit. The importing tool
needs a Python interpreter.

---
# Homework

**The axis homes into its buffer** — `examples/lectures/02-python-plants/homework/`

- The travel ends at 0.25 m against a rubber buffer: 10⁷ N/m, 4000 N·s/m
- Finish `plants/belt_axis_stop.py`: the buffer's force, `at_stop`, and its `step_limit`
- The project keeps one substep a millisecond: the plant must ask for smaller ones

Note: Your homework is the same axis homing into the end of its travel. A rubber buffer stops it at a quarter of a
metre. The starter plant has no buffer, so the carriage drives through the frame. Write the buffer's force, report the
contact, and set the step limit the stiff buffer needs, until every scenario passes.

---
# Summary

- A plant: `inputs`, `outputs`, `states`, `initial_state`, `derivatives`, `output`
- Pure functions; parameters from the constructor; `@name` from the project
- `max_step` for RK4 substeps; `integrate()` and `step_limit` when the plant knows better
- One command makes it an FMU
- Next: **Lecture 3 — Motors and actuators**

Note: To sum up: a plant is three name lists and three methods, written as pure functions, with its parameters in
the constructor. The adapter steps it with Runge Kutta in substeps, unless the plant brings its own step or its own
limit. One command turns it into an FMU. In the next lecture you meet the motors that embeddyn has built in.
