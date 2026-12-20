---
lecture: 4
title: Control design
subtitle: From a plant to a sampled controller, in the loop and in firmware
intro: >
  Welcome to the fourth lecture of the series on mechatronics co-simulation with embeddyn. In this lecture you design
  a controller in the Control workspace, check its margins, identify a motor that has no exact model, put the design
  into a project, and export it as code.
---
# From a plant to firmware

1. A **plant**: a template, a transfer function, a state space, or a motor
2. Made **discrete** at the sample time Ts, as firmware will run it
3. A **controller**: PID, LQR, LQI or pole placement, with a Kalman estimator
4. **Checks**: step, margins, poles
5. Into the **project** as a `DiscreteController`, against the full motor model
6. Out as **code**: Rust, TypeScript or C

Note: Control design in embeddyn follows the path a design takes in practice. You start from a model of the plant and
make it discrete at the sample time your firmware will use. You design a controller for it and check its step
response, its margins and its poles. Then you put it into a project, where it meets the full motor model, and finally
you export it as code for the firmware.

---
# The Control workspace

![The Control workspace: a BLDC motor identified at duty 0.5, an LQI design, step, margins and poles](../../images/lab-control.png)

- `controlkit.py`: plain numpy; the Lab's workspace is a page over it
- Saved as `controls/<id>.control.yaml`; **Add to the schematic** places the controller and the plant

Note: The Control workspace is a page of the Lab. You choose the plant and the controller, and it shows the step
response with the command, the loop's gain and phase with the margins, and the poles. All of it is
computed by the control kit module, in plain numpy. A design is saved as a small YAML file and becomes two parts on
the schematic.

---
# Plants

| Plant | From |
|---|---|
| templates | DC motor speed or angle, mass-spring-damper, first order, first order + dead time, second order, double integrator |
| motor templates | PMSM speed and current, BLDC, induction (V/f), LRA travel, ultrasonic speed |
| your own | a transfer function in s, or A, B, C, D (one input, one output) |
| **From a motor** | any preset of `motors.py`; the supply is the command's limit |
| from an actuator | a DC motor from stall torque, stall current and voltage |

- Discrete by zero-order hold or Tustin; a dead time becomes whole samples
- `dc_385_12v` at Ts = 1 ms: *the fastest pole (3.22e+03 rad/s) is fast for Ts* — the coil, which a speed loop can ignore

Note: The plant can be a template, your own transfer function or state space, or a motor preset. The preset of the
385 motor gives the exact DC motor template, with twelve volts as the command's limit. At a one millisecond sample
time the workspace warns that the coil's pole is too fast to be seen. That is fine for a speed loop: the coil settles
within a sample.

---
# PID, tuned by IMC

```text
u = Kp (b·r − y) + Ki ∫(r − y) dt − Kd dy/dt      (the derivative filtered with Td/N)
```

| `dc_385_12v`, Ts = 1 ms | aggressive | **moderate** |
|---|---|---|
| fit: K, τ, θ | 54.4 rad/s per V, 8.7 ms, 0.31 ms | the same |
| Kp, Ki | 0.159, 17.9 | **0.0361, 4.07** |
| phase margin | 55° | **81°** |
| step to 400 rad/s: rise, settling | 7 ms, 22 ms | 13 ms, 25 ms |

Note: The PID works on the error's integral and on the measurement's filtered derivative, so a set point step does
not kick it. The IMC rules fit a first order model with dead time to the plant's step, here a gain of fifty four, a
time constant of nine milliseconds and a third of a millisecond of dead time, and give the gains. Moderate settles in
twenty five milliseconds with a phase margin of eighty one degrees.

---
# State feedback: LQR, LQI, pole placement

- **LQR**: u = −K x̂ + N r; weights Q (per state) and R (the command); a static reference gain N
- **LQI**: the error's **integral** as one more state: no error left by a constant load
- **Pole placement**: the closed loop's poles in the s plane, mapped to z = e^(s·Ts)
- Only the output is measured: a steady-state **Kalman filter** estimates the rest (process and measurement noise)

| `dc_385_12v`, Ts = 1 ms | LQR Q = [1, 0], R = 1 | LQI Q = [0, 0], Qi = 100, R = 1 |
|---|---|---|
| gains | K = [0.203, 0.733] | K = [0.046, 0.137], Ki = −8.80 |
| phase, gain margin | 78°, 7.1 dB | 55°, 12.8 dB |

Note: State feedback uses every state, so it needs them all. Only the speed is measured, so a Kalman filter estimates
the current. L Q R chooses the gains that balance the states' errors against the command, with weights you set, and
a static gain scales the reference. L Q I adds the error's integral as a state, so a constant load leaves no error.
Pole placement puts the closed loop's poles where you say.

---
# Margins and poles

- The loop is broken at the plant's input: L(z) = −C(z) P(z), its gain and phase over frequency
- **Phase margin**: how much more lag before it oscillates; **gain margin**: how much more gain
- The z plane: the plant's poles and the closed loop's; the tooltips give ωn and ζ
- LQI with Qi = 10 000 instead of 100: phase margin 33°, overshoot 9.4 % — a bigger weight alone is not a better design

Note: The margins tell you how far the loop is from oscillating. The workspace breaks the loop at the plant's input
and draws its gain and phase over frequency. The phase margin is the extra lag the loop could take, the gain margin
the extra gain. Raising the L Q I's integral weight a hundred times makes it faster on paper, but the phase margin falls
to thirty three degrees and the step overshoots nine percent.

---
# Identified plants: BLDC and induction

| Preset, operating point | Speed there | Gain | ωn | ζ | Fit error |
|---|---|---|---|---|---|
| `bldc_42mm_24v`, duty 0.5 | 1950 rpm | 17.1 rad/s per V | 449 rad/s | 1.57 | 0.2 % |
| `induction_0_75kw_4p_400v`, 50 Hz | 1496 rpm | 3.12 rad/s per Hz | 157 rad/s | 0.097 | 2.0 % |

- No exact linear model: the full model runs steadily, the command steps a little, a **second-order model with a zero**
  is fitted to the mean speed
- Commutation and slip are in it; far from the operating point the loop differs (a warning above 5 % error)

Note: A brushless motor's commutation and an induction motor's slip have no exact linear model. So the workspace
identifies them: it runs the full model steadily at the operating point you set, steps the command a little, and
fits a second order model to the speed's mean response. The brushless motor fits to two tenths of a percent. The
induction motor on V over f is lightly damped, with a damping ratio of a tenth.

---
# One state space for every controller

```text
xc[k+1] = A xc[k] + B [r; y]        u[k] = C xc[k] + D [r; y]
```

- PID: states = the error's integral and the derivative's filter
- LQR, LQI, placement: the estimated states (and the integral)
- `integrators`: the states that **hold while the command is at a limit** (anti-windup)
- The same matrices run the step test, the schematic's `DiscreteController` and the exported code

Note: Whatever kind you choose, the controller ends up as one discrete state space from the reference and the
measurement to the command. The states that integrate the error are marked, and they hold while the command is at its
limit, which is the anti windup. The same matrices run in the workspace's step test, in the schematic part, and in
the exported code, so all three do the same thing.

---
# Into a project: DiscreteController

```yaml
controller:
  domain: firmware
  model: embeddyn.mechatronics.plants:DiscreteController
  options:
    backend: python
    parameters: {n: 2, a: [1.0, 0.0, 0.0, 0.0151344448], b: [0.001, -0.001, 0.0, 0.00538139078],
                 c: [4.07287824, 1.0], d: [0.0361036481, -0.0415677348], period: 0.001,
                 minimum: -12.0, maximum: 12.0, integrators: [0]}
    inputs: {reference: setpoint.value, measured: controller.measured}
    outputs: {command: controller.volts}
couplings:
  - {source: controller.volts, target: motor.duty, gain: "1/@motor.voltage"}
```

Note: In a project the design is a discrete controller part. Its parameters are the matrices, row by row, the sample
period, the limits and the integrating states. It samples every period by itself, through the adapter's advance
hook, and holds its command in between, whatever the macro step. The command is in volts, so a coupling divides it by
the supply to give the H bridge's duty.

---
# The speed loop in the Lab

![The DC motor's speed loop with the IMC-tuned PID in the Lab](lab.png)

`embeddyn lab examples/lectures/04-control/dc-speed-pid.yaml`

Note: This is the lecture's example in the Lab: the fan motor of lecture one, now with the designed PID sampled at one
millisecond. The scope shows the set point, the speed, the command in volts and the current; the multimeter shows the
mean speed error. A load of twenty millinewton metres arrives at three tenths of a second.

---
# Design and co-simulation

| PID, IMC moderate | Control workspace | co-simulation |
|---|---|---|
| rise time | 13 ms | 13.2 ms |
| settling time (±2 %) | 25 ms | 26.1 ms |
| overshoot | 0 % | 0 % |
| speed under 20 mN·m | | ≥ 366 rad/s, back to 400.0 |
| current peak | | 5.5 A |

- The co-simulation adds the motor's dry friction, the load and a 0.1 ms measurement delay
- Lecture 1's hand-tuned PI: 0.21 s to settle, a dip to 352 rad/s

Note: The co-simulation agrees with the design to about a millisecond. It adds what the design's model leaves out: the
motor's dry friction, the load and the measurement delay. Under the load the speed dips to three hundred and sixty six
radians per second and comes back to four hundred. Compare lecture one's hand tuned loop, which took a fifth of a
second to settle and dipped to three hundred and fifty two.

---
# Code: Rust, TypeScript, C

```rust
//! DC 385 speed, PID IMC: a PID controller sampled every 0.001 s, made by embeddyn's Control workspace.
pub const SAMPLE_TIME: f32 = 0.001;
pub const MIN: Option<f32> = Some(-12.0);
pub const MAX: Option<f32> = Some(12.0);
const D: [f32; 2] = [0.0361036481, -0.0415677348];
...
    pub fn step(&mut self, r: f32, y: f32) -> f32 { ... }
```

- **Code…**: Rust (`core` only, `no_std`, f32), TypeScript (doubles), C99 (floats); no allocation
- The limits and the anti-windup included; one call a sample: `step(reference, measurement)`

Note: The Code button gives the controller as source. Rust uses only the core library, so it fits no standard library
firmware. TypeScript is a class with doubles, and C is a header with floats. None allocates memory, all three have the
limits and the anti windup, and each computes exactly what the schematic part does. Call step once every sample with
the reference and the measurement.

---
# Homework

**A loop that holds its speed** — `examples/lectures/04-control/homework/`

- The starter runs an **LQR** design: perfect in the workspace, 31 rad/s low under load here
- Design a controller in the Control workspace (or with `controlkit`) that holds 400 rad/s
- …and is stiffer than the lecture's PID: a dip to 370 rad/s at most
- Put its matrices into the `DiscreteController`; scenarios: 20 mN·m, a 10.5 V battery, 30 mN·m

Note: Your homework starts from an L Q R design that looks perfect in the workspace. In the co-simulation the motor's
friction and the load leave the speed thirty one radians per second low. Design a controller that holds four hundred
under load, on a low battery and with a heavier load, and dips less than the lecture's P I D when the load arrives.
Put its matrices into the project, and explain why the first design could not.

---
# Summary

- A plant → discrete at Ts → a controller → step, margins, poles
- PID by IMC; LQR, LQI and pole placement with a Kalman estimator
- BLDC and induction motors identified at an operating point
- Every controller is one state space: the same in the workspace, the project and the code
- Next: **Lecture 5 — Firmware in the loop**

Note: To sum up: you design on a discrete plant, choose PID with IMC tuning or a state feedback with an estimator, and
check the step, the margins and the poles. Motors without an exact model are identified at an operating point. Every
controller is one state space, the same in the workspace, in the project and in the code. In the next lecture the
controller runs as real firmware.
