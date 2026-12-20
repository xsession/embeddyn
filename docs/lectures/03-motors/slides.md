---
lecture: 3
title: Motors and actuators
subtitle: Six kinds of motor, their drives, and actuators from a datasheet
intro: >
  Welcome to the third lecture of the series on mechatronics co-simulation with embeddyn. In this lecture you meet the
  motors embeddyn has built in, the drives that feed them, their presets, and the designer that makes an actuator
  from its datasheet values.
---
# The motors of motors.py

| Kind | Class | What drives it (`drive`) |
|---|---|---|
| Brushed DC | `DCMotor` | `duty` −1..1 of the `supply` (an H-bridge) |
| Synchronous (PMSM) | `PMSM` | `inverter` duties, `dq` voltages, or `foc` current references |
| Brushless DC | `BLDC` | `six_step` duty with its own halls, or `inverter` duties and enables |
| Induction | `InductionMotor` | `grid` (on line), `vf` (a frequency), or `inverter` duties |
| Vibration | `VibrationMotor` | ERM: a duty; LRA: a voltage or a sine |
| Ultrasonic | `UltrasonicMotor` | a frequency and voltage (`averaged`), or the phases cycle by cycle |

- All are Python plants: `embeddyn.mechatronics.motors:<Class>`, parameters in SI
- Every rotary motor: `angle`, `speed`, `rpm`, `torque` out, a `load` torque in

Note: The motors module has six kinds of motor, each a Python plant like the one you wrote in lecture two. Each takes
the drive it is built for: a duty for a brushed motor, inverter duties or ideal voltages for a synchronous motor, a
six step duty for a brushless one, the grid or a frequency for an induction motor. Every rotary motor gives its angle,
speed and torque, and takes a load torque against the motion.

---
# Brushed DC

```text
L di/dt = duty·V − R i − ke ω          J dω/dt = ke i − b ω − Fc − load / (N η)
```

- `ke` is both the back-EMF constant (V·s/rad) and the torque constant (N·m/A)
- A gearbox: `gear_ratio` N and `efficiency` η; angle, speed and torque at the output
- `coulomb`: dry friction that **holds** the shaft below it; `drag`: a fan's ω² loss; `brush_drop`
- The coil is stepped **exactly** (`integrate`), so any substep works

Note: The brushed motor is the simplest. The duty sets the voltage across the coil, the back E M F opposes it, and
the same constant turns current into torque. A gearbox with its ratio and efficiency is part of the model, so speed
and torque are those at the output. Dry friction holds the shaft until the torque exceeds it. The coil's current is
stepped exactly, as in lecture two.

---
# Synchronous: PMSM

```text
Ld id' = vd − R id + ωe Lq iq          Lq iq' = vq − R iq − ωe (Ld id + ψ)
torque = 1.5 p (ψ iq + (Ld − Lq) id iq)
```

- In the rotor's **dq frame**: id makes no torque (in a surface magnet motor), iq does
- `inverter`: firmware's three duties `a`, `b`, `c` (FOC or sine PWM in the firmware)
- `dq`: `vd`, `vq` from an ideal modulator; `foc`: `id_ref`, `iq_ref` with current loops and the voltage limit
- `ld ≠ lq`: an interior magnet motor with reluctance torque

Note: The synchronous motor is modelled in the rotor's frame, where the currents are constant at constant torque. The
q current makes the torque, the d current does not, unless the two inductances differ, as in an interior magnet
motor. Three drives: the inverter, where your firmware does the field oriented control, ideal d q voltages, or a
complete current controlled drive that takes current references.

---
# Brushless DC: six-step

- Three star-connected phases with **trapezoidal** back-EMF; the star point floats
- `six_step`: a `duty`, and the motor's own halls commutate it (a sensored ESC)
- `inverter`: firmware drives `a`, `b`, `c` and enables `en_a/b/c`, reads `hall_u/v/w`
- A floating phase's current dies through the diodes in `off_time`

| Hall UVW | 101 | 100 | 110 | 010 | 011 | 001 |
|---|---|---|---|---|---|---|
| drives | A+ B− | A+ C− | B+ C− | B+ A− | C+ A− | C+ B− |

Note: The brushless DC motor has three phases with a trapezoid shaped back E M F. Two phases conduct at a time, in six
steps per electrical turn. With the six step drive the motor commutates itself from its hall sensors, like a sensored
speed controller. With the inverter drive your firmware reads the halls and switches the bridges, and it must follow
the table on this slide.

---
# Induction motor

```text
ψs' = vs − Rs is        ψr' = −Rr ir + j p ω ψr        torque = 1.5 p (ψs × is)
```

- Stator and rotor fluxes in the stator frame: the cage, the slip, the start current, all of it
- `grid`: on line at the rated voltage and frequency while `on` > 0.5
- `vf`: an inverter with V/f; the `frequency` in Hz, the voltage from `boost` up to the rated one
- `inverter`: the bridge's three duties from firmware

Note: The induction motor is modelled by its stator and rotor fluxes, so the slip, the starting current and the
torque all come out of the equations. On the grid it starts direct on line when its on input goes high. With the V
over f drive an inverter feeds it a frequency, with the voltage rising in proportion. Or your firmware drives the
bridge itself.

---
# Vibration and ultrasonic motors

| Motor | Drive | What it does |
|---|---|---|
| coin ERM, 10 mm, 3 V | duty 1 | 12 380 rpm, 0.34 g in a 100 g body |
| coin LRA, 175 Hz | sine, 2 V rms at 175 Hz | 0.92 g in a 100 g body |
| ultrasonic, 60 mm | 130 V, 200 Hz above the peak | 148 rpm |
| ultrasonic, 60 mm | 130 V, 1 kHz above the peak | 133 rpm |

- ERM: a small DC motor turning an eccentric mass, force m r ω²
- LRA: a mass on a spring at resonance, moved by a coil
- Ultrasonic: the speed peaks at 39.85 kHz; below it the wave collapses (the pull-out)

Note: Vibration motors shake a body. The eccentric rotating mass is a tiny DC motor with an off-centre weight. The
linear resonant actuator is a mass on a spring that a coil drives at its resonance. The ultrasonic motor is driven
by a frequency just above its resonance: higher is slower, and below the peak the travelling wave collapses and the
speed falls away. These numbers come from runs of the presets.

---
# Presets and steps

| Preset | Kind | Ratings |
|---|---|---|
| `dc_385_12v` | DC | 6000 rpm, 0.3 A no-load, 6 A stall |
| `dc_gearmotor_25mm_12v` | DC | 34:1, about 260 rpm at the output |
| `bldc_42mm_24v` | BLDC | 8 poles, 4000 rpm |
| `pmsm_servo_400w` | PMSM | 3000 rpm, 1.27 N·m rated |
| `induction_0_75kw_4p_400v` | induction | 1400 rpm at 50 Hz |
| `usm_60mm_40khz` | ultrasonic | about 150 rpm |

- 19 presets: made-up typical motors, not a maker's data — `motors.PRESETS`
- Substep per kind (`motors.MAX_STEP`): DC 20 µs, PMSM 10 µs, **BLDC 5 µs**, induction 20 µs

Note: Each kind has presets of common sizes, nineteen in all. They are typical motors, not one maker's data sheet. The
Lab sets each motor's substep from its fastest electrical time: twenty microseconds for most, ten for the synchronous
motor, and five for the brushless one, whose commutation must be resolved. The macro step stays what the exchanges
need; each motor takes its own substeps.

---
# The bench in the Lab

![Four motors on one bench in the Lab: speeds and phase currents on two scopes](lab.png)

`embeddyn lab examples/lectures/03-motors/motor-bench.yaml`

Note: The lecture's example is a bench of four motors. One switch starts all of them at twenty milliseconds, and one
load step at a third of a second loads them all. Couplings scale that step to a load that suits each motor. The first
scope shows the four speeds, the second their phase currents, and the multimeter the speed an encoder reads from the
DC motor's shaft.

---
# The bench's numbers

| Motor | Drive | Free | Loaded | Current peak |
|---|---|---|---|---|
| DC 385, 12 V | duty 1 | 623 rad/s | 503 rad/s (20 mN·m) | 5.5 A |
| BLDC 42 mm, 24 V | six-step, duty 1 | 409 rad/s | 337 rad/s (0.2 N·m) | 28 A from the supply |
| PMSM 400 W | vq = 60 V, vd = 0 | 261 rad/s | 206 rad/s (0.5 N·m) | 7.0 A a phase |
| induction 0.75 kW | on line | 1496 rpm | 1461 rpm (3 N·m) | **11.5 A** a phase |

- The induction motor is at 1350 rpm 40 ms after switching on; its start current is 5× its 2.1 A under load
- The PMSM with fixed dq voltages droops: it needs the current loops of FOC

Note: The brushed motor runs close to its six thousand rpm and slows a fifth under load. The brushless motor starts
with a large current, because nothing limits it. The synchronous motor on fixed d q voltages loses a fifth of its
speed under load, which is why real drives control its currents. The induction motor started on line reaches speed in
forty milliseconds, drawing eleven and a half amperes. Remember that number for the homework.

---
# Encoders, lightly

```yaml
encoder:
  model: embeddyn.mechatronics.plants:MotorEncoder
  options:
    parameters: {preset: incremental_500, speed_method: period, period: 0.001}
    inputs: {angle: dc.angle}
    outputs: {count: encoder.count, speed_estimate: encoder.speed}
```

- Kinds: incremental, hall, absolute, sin/cos, resolver; presets for each
- Speed by difference, edge period, filtered difference or a PLL, sampled every `period`
- On the bench: 503.27 rad/s estimated, 503.27 rad/s true

Note: An encoder part reads a motor's angle and gives what firmware would see: the count, the levels of its pins, the
measured position and a speed estimate taken once every sample period. There are incremental, hall, absolute, sine
cosine and resolver encoders. On the bench, a five hundred line encoder on the DC motor estimates its speed from the
edge period and agrees with the true speed to the hundredth.

---
# Actuators from a datasheet: + Actuator

![The actuator designer: an induction motor from its nameplate](../../images/lab-actuator-designer.png)

- Servo, gearmotor, stepper, linear actuator, solenoid, or one of the motors
- No-load speed, stall torque and current → R, ke; a nameplate → the induction motor's circuit
- Saved as `<id>.actuator.yaml`; on the schematic, or on a board that firmware drives

Note: Often you have a data sheet, not a model. The plus actuator button opens a designer that starts from the
closest template and takes the values a data sheet gives: no load speed, stall torque and current, or an induction
motor's nameplate. It works out the model's parameters and runs it as you type. The actuator is saved in your own
folder and can go on the schematic, or on a board whose firmware drives it.

---
# Homework

**A soft start for the conveyor** — `examples/lectures/03-motors/homework/`

- The induction motor now starts a conveyor: 0.05 kg·m², 4 N·m from 1.6 s
- On line it draws **12.4 A**; the fuse allows 6 A
- Change its drive to V/f and ramp the frequency: under 6 A, at 1350 rpm within 1.5 s
- It must work for a full conveyor too: 0.07 kg·m², 5 N·m

Note: Your homework is a soft start. The induction motor of the bench now drives a conveyor with twenty times the
inertia. Started on line it draws over twelve amperes, twice what the fuse allows. Change its drive to V over f, feed
it a frequency ramp, and find a ramp that keeps the current low and still reaches speed in time, for an empty and a
full conveyor.

---
# Summary

- Six kinds of motor, each with the drives it is made for, and 19 presets
- The drive is a parameter: the pins follow it
- Coils stepped exactly where they can be; otherwise a substep per kind
- Encoders read a shaft as firmware does; **+ Actuator** makes a motor from its datasheet
- Next: **Lecture 4 — Control design**

Note: To sum up: embeddyn has six kinds of motor, each with the drives it is made for, and presets of common sizes.
The drive is a parameter, and the part's pins follow it. Encoders read a shaft the way firmware does, and the
actuator designer makes a motor from a data sheet. In the next lecture you design the controllers that drive them.
