# Control

Design a sampled controller for a plant, see what the loop does, and take the controller away as code or as
schematic parts.

| | |
|---|---|
| **Open it** | the **Control** button of the activity bar (no keyboard shortcut) |
| **Needs** | nothing |
| **Works on** | control designs, `controls/<id>.control.yaml`: yours in the folder for control designs (Settings, Saving locations; `EMBEDDYN_CONTROLS_DIR`) or a library's `controls/` folder, and the examples in `examples/mechatronics/controls` |

![The Control workspace: an LQI design for the speed of a DC motor, with its step, margins and poles](../images/lab-control.png)

This is a workspace of the Lab itself, not a frame around another tool. You describe the plant on the left, choose
a controller, and the plots on the right answer at once.

## When to use it

- You have a motor, a heater or a mass on a spring and need gains that work.
- You want to know whether the loop is stable, and by how much, before firmware exists.
- You want to see what a slow sample time, a command limit or a coarse encoder does to the loop.
- You need the controller as code for the firmware.

## Your first five minutes

The example is `examples/mechatronics/controls/heater_pid_imc.control.yaml`, "Heater, PID tuned by IMC".

1. Open the Lab and click **Control**.
2. In **Design**, choose *Heater, PID tuned by IMC* in the group **Examples**. The four plots fill in: **Step
   response**, **Command**, **Open loop, broken at the plant input** and **Poles (z plane)**.
3. Read the report under the plots. The card **Step** has the rise time, settling time and overshoot. The card
   **Stability** says whether the closed loop is stable, with the phase margin and the gain margin.
4. On the left, under **Controller**, change **Tuning** from *IMC, moderate* to *IMC, aggressive*. The step gets
   faster and the margins get smaller. That trade is what this tab is for.
5. Under **Test**, set a **Load step** and a **Command max**. Now you see how the loop takes a disturbance, and
   how long the command stays at its limit.
6. Press **Code…**. The controller is there in Rust, TypeScript and C: one call a sample.
7. Open a project and press **Add to the schematic**. The controller and its plant are placed, wired in a loop,
   with a slider for the reference.

An example is not changed in place: **Save** makes your own copy of it. **New** starts a design from nothing: a DC
motor with a PID controller.

## What is on the screen

| Area | What it does |
|---|---|
| **Design**, **New** | your designs and the examples; a new design |
| **Plant** | **From** a template, a motor, a transfer function, a state space, or one of your actuators |
| **Sampling** | **Ts**, the sample time, and **Discrete by** zero-order hold or Tustin |
| **Controller** | **Kind**: PID, LQR (state feedback), LQI (with integral action) or Pole placement, with its gains or weights |
| **Encoder** | lets the controller read the output through an encoder instead of exactly |
| **Test** | **Duration**, **Reference step**, **Load step**, **Noise**, **Command min** and **Command max** |
| the four plots | the step, the command, the open loop with its margins, and the poles |
| the report | the cards **Step**, **Stability** and **Checks**, with the gains and the discrete matrices |
| **Code…** | the controller as Rust (`no_std`), TypeScript or C, with its limits and anti-windup |
| **Save**, **Delete** | save the design, or delete one of yours |
| **Add to the schematic** | saves it and puts the controller and its plant on the schematic |

## A tuning session, with pictures

![Changing the tuning of the heater's PID and watching the plots](../images/lab/control-tune.gif)

Every change is calculated at once; there is no button to press. Read the plots in this order:

1. **Open loop, broken at the plant input.** The dotted lines mark where gain and phase cross. The numbers above
   the plot are the margins: *PM*, the phase margin, and *GM*, the gain margin. Below about 45° and 6 dB a loop
   gets nervous.
2. **Poles (z plane).** All closed-loop poles must lie inside the circle. A pole near the edge is a slow or a
   ringing mode.
3. **Step response.** The reference is the dashed line. The dip later on is the load step of **Test**.
4. **Command.** The dashed lines are the limits. A command that lies on its limit for long means that the actuator
   is too small, whatever the gains are.

![The heater with the aggressive tuning: plots, step data, margins, gains](../images/lab/control-pid.png)

The cards below the plots hold the same as numbers: rise and settling time, overshoot, the largest error after the
load step, the share of time at the limit, the margins, whether the plant can be controlled and observed, and the
discrete matrices.

### The code

**Code…** shows the controller in three languages. The matrices are constants, the limits and the anti-windup are
in it, and the Rust module uses only `core`, so it goes into firmware as it is.

![The generated controller in Rust](../images/lab/control-code.png)

**Copy** takes the text, the button beside it saves the file under the name of the design.

## How it connects to the rest

- **To the schematic.** A saved design is two parts in [Design](design.md): `control_<id>`, the controller, and
  `controlplant_<id>`, the plant. Saving again updates the parts already placed. With an encoder, its part sits
  between the plant and the controller.
- **To firmware.** The code from **Code…** computes what the schematic part computes. First tune here, then run
  the part in the co-simulation, then put the code into the firmware and run that in [Emulation](emulation.md).
- **From the motors.** *Plant, From a motor* takes any motor preset of the parts library as the plant.
- **To the plots.** Run the loop in a project and look at it in [Monitor](monitor.md).

## Go deeper

- [Control workspace](../reference/lab.md#control-workspace) in the Lab reference: the plants, how each controller
  is made, the encoders and the generated code.
- [Motors](../reference/lab.md#motors): the motor models a plant can come from.
- [Lecture 4: Control design](../lectures/04-control/index.md).
- Tutorials: [DC motor speed loop](../tutorials/dc-motor.md) and
  [Tuning controller gains](../tutorials/tuning.md).
