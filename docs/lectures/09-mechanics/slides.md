---
lecture: 9
title: "Mechanics: MuJoCo and SolidCraft"
subtitle: Multibody plants, gearboxes, the 3-D view and the CAD behind them
intro: >
  Welcome to lecture nine of the series on mechatronics co-simulation with embeddyn. In this lecture the mechanics
  become a multibody model in MuJoCo: you drive a rotary table through a gearbox, compare it with its one-line
  stand-in, and see where SolidCraft's CAD and its studies come in.
---
# From one equation to a mechanism

- So far the mechanics were one rotor: `J dω/dt = τ − b·ω − τ_load`
- A real mechanism has links, gravity, joint limits, contact, bodies that move each other
- **MuJoCo**: a multibody physics engine, in the same process, exact to the bit on a rerun
- The plant is an **MJCF** file: bodies, joints, geoms, actuators, sensors

Note: Until now the mechanics were one rotor: inertia times acceleration equals torque minus damping minus load. A
real mechanism has links that move each other, gravity, joint limits and contacts. MuJoCo is a multibody physics
engine that handles all of that. embeddyn runs it in the same process, and its whole state can be saved and restored,
so a rerun gives the same result to the bit. The plant is an MJCF file.

---
# The MJCF of a rotary table

```xml
<option timestep="0.0005" integrator="implicitfast" gravity="0 0 -9.81"/>
<body name="table" pos="0 0 0.01">
  <joint name="spin" type="hinge" axis="0 0 1" damping="0.05"/>
  <geom name="plate" type="cylinder" size="0.25 0.01" mass="4.0"/>
  <body name="fixture" pos="0.2 0 0.04">
    <geom type="box" size="0.03 0.03 0.03" mass="2.0"/>
    <site name="fixture_site"/>
  </body>
</body>
<actuator><motor name="table_motor" joint="spin" gear="1"/></actuator>
```

- `examples/lectures/09-mechanics/turntable.xml`: a 4 kg plate, a 2 kg fixture 0.2 m off the axis
- The axis is vertical: gravity puts no torque on the joint

Note: Here is the lecture's plant. A steel plate of four kilograms turns on a vertical hinge with a little bearing
damping, and carries a two kilogram fixture twenty centimetres off the axis. A site on the fixture carries an
accelerometer. The actuator is a plain motor with a gear of one: the project feeds it the torque at the table. Because
the axis is vertical, gravity pulls along it and puts no torque on the joint.

---
# A MuJoCo instance

```yaml
table:
  domain: mechanical
  model: turntable.xml
  options:
    backend: mujoco
    inputs:  {"ctrl:table_motor": mechanical.motor_torque, "qfrc:spin": table.load_force}
    outputs: {"qpos:spin": mechanical.position, "qvel:spin": mechanical.velocity,
              "xpos:fixture[0]": table.fixture_x, "sensor:fixture_acc[0]": table.fixture_acc_x}
```

- In: `ctrl:<actuator>`, `qfrc:<joint>`; out: `qpos`, `qvel`, `qfrc_act`, `sensor:<name>[i]`, `xpos:<body>[i]`
- The macro step (0.5 ms) must be a whole number of MuJoCo timesteps

Note: The instance names the MJCF file and maps model addresses to signals. Inputs are actuator controls and
generalised forces on joints. Outputs are joint positions and speeds, actuator torques, sensors and body positions,
with an index for a component of a vector. MuJoCo takes whole timesteps, so the macro step must be a multiple of the
model's timestep. Here both are half a millisecond.

---
# Who owns the motor, who owns the gear?

```yaml
couplings:
  - {source: electrical.motor_current, target: motor.torque, gain: "@motor.k"}
  - {source: motor.torque, target: mechanical.motor_torque, gain: "@gear.ratio"}
  - {source: mechanical.velocity, target: motor.speed, gain: "@gear.ratio"}
  - {source: motor.speed, target: electrical.back_emf, gain: "@motor.k"}
```

- The winding is the electrical instance; MuJoCo sees a plain `<motor>` with the table's torque
- One parameter, `gear.ratio`, multiplies the torque out and the speed back
- Do not use MuJoCo's `dcmotor` as well: the winding would count twice

Note: The winding belongs to the electrical instance, the averaged model of lecture eight. The gearbox is two pairs of
couplings: the motor torque times the ratio goes to the table, and the table speed times the ratio comes back as the
motor speed for the back EMF. One parameter feeds both, so the two can never disagree. MuJoCo's own DC motor actuator
would model the winding a second time, so it stays a plain motor.

---
# The 1-DOF stand-in

- `--mock` replaces every firmware, electrical and mechanical instance with a built-in stand-in
- The mechanical one is `J dω/dt = τ − b·ω − τ_load` on **fixed signal names**:
  `mechanical.motor_torque`, `load_torque`, `inertia`, `damping` → `mechanical.position`, `velocity`
- So the lecture's project uses those names, with `J` and `b` from the MJCF:

```yaml
mechanical.inertia: {domain: mechanical, unit: kg*m^2, initial: 0.2062}   # 0.5·4·0.25² + 2·0.2² + 0.0012
mechanical.damping: {domain: mechanical, unit: N*m*s/rad, initial: 0.05}
```

Note: The mock flag replaces every firmware, electrical and mechanical instance, Python ones included, with a
built-in stand-in. The mechanical stand-in is the one rotor equation, and it reads and writes fixed signal names. The
lecture's project uses those names and gives the stand-in the table's inertia about its axis and the joint's
damping, worked out from the MJCF. Zero point two zero six two is also what MuJoCo's own mass matrix says.

---
# MuJoCo against the stand-in

| Metric | MuJoCo | `--mock` |
|---|---|---|
| `speed.settling_time` (±2 % of 10 rad/s) | 0.2615 s | 0.2615 s |
| `speed.overshoot` | 0.59 % | 0.58 % |
| `loaded.min` (1.5 N·m from 0.6 s) | 9.794 rad/s | 9.794 rad/s |
| `load_current.mean` | 1.732 A | 1.732 A |
| `energy.integral` | 51.92 J | 51.92 J |
| fixture's accelerometer, x (at 10 rad/s) | −20.0 m/s² | not there |

- Same inertia and damping, same answer; MuJoCo adds what one equation cannot: ω²·r on the fixture

Note: Here are both runs. With the same inertia and damping the stand-in and MuJoCo agree to the fourth digit, which
is how you check a stand-in. MuJoCo gives what one equation cannot: the accelerometer on the fixture reads minus twenty
metres per second squared, omega squared times r at ten radians per second. Add a tilted axis, a link or a contact,
and only MuJoCo stays right.

---
# When the stand-in does not fit

```bash
embeddyn mechatronics run examples/mechatronics/mujoco-arm.yaml           # lift.final_value 1.203 rad
embeddyn mechatronics run examples/mechatronics/mujoco-arm.yaml --mock    # lift.final_value 0.0, current 0 A
```

- `mujoco-arm.yaml` (Tutorial 3) uses its own names: `arm.angle`, `motor.torque`
- Its PI controller and `DCMotorRL` are Python, but in core domains: `--mock` replaces them too
- A project meant to run with `--mock` must be built for its stand-ins

Note: The arm of tutorial three shows the other side. With MuJoCo its lift reaches one point two radians. With the
mock flag every number is zero, because its controller, motor and arm all sit in core domains and are replaced, and
the stand-ins read signal names that the arm project does not use. So decide early whether a project must also run
with its stand-ins, and name its signals for them.

---
# The Lab: schematic and 3-D view

![The rotary table in the Lab](lab.png)

`embeddyn lab examples/lectures/09-mechanics/turntable.yaml`

Note: In the Lab the table is a schematic: the set point, the mock speed controller, the averaged driver, the MuJoCo
table and the load. The scope shows target and speed, the motor current and the torque at the table. The multimeter
shows the current's RMS. Run it again with another gear ratio as a parameter override: the current under load falls
as the ratio rises.

---
# The 3-D view

![The MuJoCo arm in the 3-D view](../../images/lab-3d-arm.png)

- Scene bodies follow signals: a pendulum, a servo horn, any catalogue part
- Drag to orbit, shift-drag to pan, wheel to zoom; it follows the replay cursor
- **Split** shows the schematic and the 3-D view side by side

Note: The three D view shows the mechanism moving with the run. Scene bodies such as a pendulum or a servo horn
follow a signal, here the arm's angle in tutorial three. You orbit, pan and zoom with the mouse, and the view follows
the replay cursor like every instrument. The split view puts the schematic beside it.

---
# SolidCraft: the CAD behind the plant

![The Mechanical workspace with a design, its mass and its exports](../../images/lab-mechanical.png)

- Parametric CAD: sketches, features, assemblies with joints, sheet metal, STEP
- **Export for the other engines**: STEP, GLB, STL, **URDF**, **SDF**, **MJCF**
- MJCF → a MuJoCo plant; URDF or SDF → Webots or Gazebo; mass and inertia from `inspect`

Note: The mechanism comes from CAD. SolidCraft is a parametric CAD program, kept as a submodule, and the Lab's
mechanical workspace holds its designs. One button exports a design for the other engines: STEP and meshes, URDF and
SDF for Webots and Gazebo, and MJCF for a MuJoCo plant. The workspace also reads mass and volume, so the inertia of a
stand-in can come from the design. Linking the exported MJCF to a project is still done by hand.

---
# Multiphysics studies, in one slide

![A Multiphysics study in SolidCraft](../../images/solidcraft-mp-workspace.png)

- Airflow and heat through an enclosure: fans, heat sources, natural convection
- Dust and climate; also sound, vibration modes, light, X-ray studies
- A **study** lives in the design; the `cfd-solve` companion runs it; results stay with the design

Note: SolidCraft's multiphysics workspace answers questions about the air and heat in the design: does the board
stay under its limit in this enclosure with this fan, what if the inlet is half blocked. It also has studies of dust,
sound, vibration modes and light. A study keeps a link to the design and a companion program solves it. The results
do not flow into a Lab run yet; they are limits and margins for your component models.

---
# Homework

**A gearbox for the rotary table** — `examples/lectures/09-mechanics/homework/`

- Someone fitted a **40:1** gearbox: the table never reaches 10 rad/s
- Choose `gear.ratio` so the table settles within 0.4 s, holds 9 rad/s under 1.5 and 2.5 N·m,
  and the motor draws at most 2.5 A under load
- Work out both bounds of the ratio before you run it

Note: Your homework is the gearbox. The starter's forty to one ratio leaves the motor out of voltage before the table
reaches ten radians per second. A small ratio fails the other way: the motor needs too much current under the cutting
force. Work out both bounds from the motor constant, the supply and the load, then pick a ratio between them and
check it with verify.

---
# Summary

- MuJoCo plants are MJCF files; inputs and outputs are **model addresses** mapped to signals
- The winding and the gear stay in the project; MuJoCo gets a plain `<motor>`
- `--mock` swaps in a 1-DOF rotor on fixed names: give it the MJCF's `J` and `b` and compare
- SolidCraft designs export MJCF, URDF and SDF; Multiphysics studies the air and heat
- Next: **Lecture 10 — State machines, HMI and displays**

Note: To sum up: a MuJoCo plant is an MJCF file whose addresses map to signals. The winding and the gear stay in the
project, and MuJoCo gets a plain motor. The mock stand-in is one rotor on fixed signal names; give it the right
inertia and damping and compare it with MuJoCo. SolidCraft supplies the geometry and the studies. Next time we look
at the logic and the operator: state machines, panels and displays.
