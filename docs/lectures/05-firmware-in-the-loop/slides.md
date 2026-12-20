---
lecture: 5
title: Firmware in the loop
subtitle: Real firmware in Renode, wired to the model by its pins
intro: >
  Welcome to lecture five. Until now the controller was a Python block. In this lecture the controller is real
  firmware: an ELF file for an STM32L476, running in the Renode emulator, reading its ADC and driving its timer while
  a model of a hobby servo answers. You learn how the pins become signals, how time is shared, and how to watch and
  debug the firmware while it runs.
---
# Why the real firmware?

- A Python controller is the **design**; the firmware is what **ships**
- Only the firmware has its own:
  - ADC scaling, integer rounding, frame timing
  - slew limits, fault monitors, start-up code
  - bugs
- Firmware in the loop runs the **unmodified ELF** against the model

Note: A Python controller tells you whether the design can work. The firmware is what actually goes into the
product, and it has things the design does not: the scaling of its ADC, its rounding, its frame timing, its start-up
code, its fault monitor, and its bugs. Firmware in the loop runs the unmodified program, the same file you would
flash, against the model of everything around it.

---
# Renode: an emulated microcontroller

```text
embeddyn ── RunFor(1 ms) ─────────▶ Renode (virtual time)
         ◀── pin edges, ADC, RAM ──  rc-servo-l476.elf on an STM32L476
```

- Renode emulates the **CPU and its peripherals**: timers, GPIO, ADC, UART, CAN, SPI, I²C
- embeddyn drives it over the **External Control** API, a TCP protocol
- Virtual time moves **only when embeddyn says so**: runs are repeatable

Note: Renode emulates a whole microcontroller: the processor and its peripherals, timers, GPIO ports, the ADC and
the serial ports. embeddyn talks to it over a TCP protocol called External Control. Every macro step it writes the
inputs, tells Renode to run for exactly one step of virtual time, and reads the outputs. Virtual time only moves when
embeddyn asks, so two runs give the same result.

---
# The renode instance

```yaml
mcu:
  domain: firmware
  options:
    backend: renode
    launch: true                       # start Renode, stop it at the end
    script: ../../mechatronics/renode/stm32l476-servo.resc
    firmware: ../../mechatronics/firmware/rc-servo-l476.elf
    machine: l476
    port: auto                         # a free External Control port
    bindings: ../../mechatronics/bindings/renode-rc-servo.yaml
    variables: {quantum: "0.00001"}
```

Note: The firmware is an instance with the renode backend. The script is an ordinary Renode script: it creates the
machine, loads the platform description and the ELF. The firmware option becomes the bin variable of that script.
Launch true means embeddyn starts Renode itself, and port auto picks a free port, so two runs can go on at once. The
bindings file says how pins become signals.

---
# Bindings: pins become signals

| Signal | Binding | Firmware side |
|---|---|---|
| `mcu.servo_pulse` | `gpio_pulse_width`, timer2 pin 0 | TIM2 CH1 on PA0, 50 Hz |
| `mcu.fault_led` | `gpio_state`, gpioPortA pin 5 | PA5 |
| `mcu.setpoint_deg` | `sysbus`, 0x2000003C, float32 | a variable in RAM |
| `operator.command_voltage` | `adc`, adc1 channel 1, scale 1e6 | PC0, ADC1 IN1 |
| `servo.feedback_voltage` | `adc`, adc1 channel 2, scale 1e6 | PC1, ADC1 IN2 |

- **Outputs** are read after each step, **inputs** written before it
- `scale`: Renode's STM32 ADC model takes **microvolts**

Note: A binding connects one signal to one thing in the machine. Outputs are read after every step: the width of the
servo pulses from the timer's pin edges, the level of the LED pin, a float in the firmware's RAM. Inputs are written
before every step: the two potentiometer voltages go to ADC channels. The scale matters. This ADC model takes
microvolts, so volts are multiplied by a million.

---
# The plant: an RC servo

```yaml
servo:
  domain: mechanical
  model: embeddyn.mechatronics.plants:RCServo
  options:
    backend: python
    max_step: 1.0e-4
    inputs: {pulse_width: mcu.servo_pulse, load_torque: arm.load_torque}
    outputs: {angle_deg: servo.angle_deg, feedback_voltage: servo.feedback_voltage}
```

- Pulse decoder, amplifier, motor, gearbox, horn, **feedback pot**
- 1.5 ms is the centre; ±1 ms is ±90°
- An operator profile replays the command pot and a 0.3 N·m load

Note: The servo is a Python model: a pulse decoder, a proportional amplifier, a motor with a gearbox, and the horn.
Its feedback potentiometer gives a voltage that goes back to the firmware's second ADC channel. A recorded operator
profile turns the command pot to plus forty five, minus forty five and plus thirty degrees, and puts a load of zero
point three newton metres on the horn at one and a half seconds.

---
# Time: macro step and quantum

- **Macro step** 1 ms: one `RunFor` of 1 ms; ADC values change once a step
- The firmware's own frame: **20 ms** (TIM2 period), so the step is 20× finer
- **Sync quantum**: how often Renode's CPU stops to sync, set in the script
- Measured on this build: pulse widths came out to 1 µs at a 10 µs and a 100 µs quantum;
  2.5 s of virtual time took about 13 s and 10 s of wall time

Note: Two times matter. The macro step is how often embeddyn and Renode exchange values, here one millisecond,
twenty times finer than the firmware's twenty millisecond servo frame. The sync quantum is Renode's own: how often
its processor stops to synchronise. On the build used for this lecture, the pulse widths came out to the microsecond
with both a ten and a hundred microsecond quantum. The coarser one only saved wall time.

---
# Running it

```bash
make -C examples/mechatronics/firmware/rc-servo-l476     # once: the ELF
export RENODE_BIN=/path/to/renode
embeddyn mechatronics run examples/lectures/05-firmware-in-the-loop/rc-servo.yaml -o servo.csv
```

| Metric | Value |
|---|---|
| `move_up.overshoot` / `settling_time` | 2.8 % / 0.169 s |
| `move_down.overshoot` / `settling_time` | 0.87 % / 0.256 s |
| `loaded_hold.mean` (target 30°, 0.3 N·m) | 29.64° |
| `trim.mean`, `current.peak` | 1.55°, 2.26 A |

Note: Build the firmware once, point the Renode variable at the emulator, and run. Two and a half seconds of virtual time took
about thirteen seconds here, Renode's start included. The move up overshoots by less than three percent and settles
in under two tenths of a second. Under load the proportional servo would droop, but the firmware's trim integrator
adds one and a half degrees and holds twenty nine point six.

---
# The Lab

![The RC servo in the Lab: firmware, servo, console, scope and fault LED](lab.png)

`embeddyn lab examples/lectures/05-firmware-in-the-loop/rc-servo.yaml`

Note: In the Lab the firmware is a part like any other. Its wires are the bindings. The scope shows the command
voltage, the set point the firmware computed, the servo angle and the trim. The fault LED part lights when pin A5
goes high, and the multimeter shows the pulse width.

---
# The console

```yaml
uarts:
  - {name: console, peripheral: sysbus.usart2, signal: mcu.console}
signals:
  mcu.console: {domain: firmware, kind: event}
```

```text
0.081 s  t=100 sp=2 fb=3 trim=0 pulse=1500 fault=0
2.281 s  t=2300 sp=3000 fb=2952 trim=147 pulse=1850 fault=0
```

- Every line is an **event** with its virtual time; the serial monitor sends `R` to clear a fault
- Values in 0.01°: set point 30.00°, feedback 29.52°, trim 1.47°

Note: The firmware prints a telemetry line on USART2 every hundred milliseconds. Each line becomes an event with its
virtual time stamp. In the Lab the serial monitor shows them and can send text back: the letter R clears a latched
fault. The console is the cheapest way to see inside the firmware, and it is the first thing to read when a binding
looks wrong.

---
# Faults: does the firmware catch them?

```yaml
- name: feedback-pot-stuck
  faults: [{name: feedback-pot-stuck, signal: servo.feedback_voltage, type: stuck, start: 1.2 s}]
  expect: [{metric: fault_trip.time, min: 1.2, max: 2.5}]
```

| Scenario | Result |
|---|---|
| nominal | no trip, hold 29.64° |
| feedback pot stuck at 1.2 s | LED on at **1.70 s** |

![The pot sticks; the firmware trips 0.5 s later](../../images/tutorial-rc-servo-fault.png)

Note: A fault changes what the firmware sees. Here the feedback pot sticks at one point two seconds while the horn
moves on. The firmware trips when the set point and the feedback disagree by more than twenty five degrees for
twenty five frames, half a second. It did, at one point seven seconds. This is a test of the fault monitor that
needs no bench and breaks no servo.

---
# What --mock does here

- `--mock` replaces **every** firmware, electrical and mechanical instance by a built-in stand-in
- The stand-in firmware is a PI controller on fixed names (`firmware.measured_velocity` → `firmware.pwm_duty`)
- Here: no pulses, no servo; every scenario fails (`servo.angle_deg` stays 0)
- So this project says `mock: false` and `skip_unless: EMBEDDYN_LECTURE_RENODE`

Note: Mock mode is useful, but know what it does. It swaps every firmware, electrical and mechanical instance for a
built in stand in. The firmware stand in is a small PI controller on fixed signal names. For this servo nothing would
be left: the angle stays at zero and every check fails. So the lecture's servo runs only with real Renode, and its tests
only when the lecture's Renode variable is set.

---
# Debugging with GDB and cortex-debug

```text
renode -e '$bin=@app.elf; include @board.resc; machine StartGdbServer 3333;
           emulation CreateExternalControlServer "embeddyn" 21240'
```

- Start Renode yourself with **both** servers, set `launch: false` and the port
- VS Code + cortex-debug, `servertype: external`, `gdbTarget: localhost:3333`
- A breakpoint stops virtual time: the co-simulation waits with it

![cortex-debug paused in emulated firmware](../../images/chsm-cortex-debug.png)

Note: To debug, start Renode yourself with two servers: Renode's GDB stub and the External Control server, and set
launch to false with the same port. cortex-debug in VS Code connects to the GDB stub. Breakpoints, stepping and
variables work as on hardware, with no probe. A breakpoint freezes virtual time, so the plant waits too.

---
# Homework

**Bind the servo on a new bench** — `examples/lectures/05-firmware-in-the-loop/homework/`

- The bindings are written out in the project, and **two are wrong**
- Use the console, the scope and the firmware's pin list to find them
- `verify --check scenarios` must pass: the moves, the hold, no false trip, and the trip on a stuck pot

Note: Your homework is the same servo on a new test bench. The bindings are written into the project, and two of them
are wrong. The servo does not follow the command, and the fault test sees nothing. Use the console, the scope and the
firmware's pin list to find both mistakes, then make every scenario pass.

---
# Summary

- A **renode** instance runs the unmodified ELF; a script makes the machine
- **Bindings** turn pins, ADC channels and RAM into signals; mind the units
- The **macro step** and the **sync quantum** are two different times
- The **console**, faults and **GDB** show what the firmware does
- Next: **Lecture 6 — sensors, encoders and buses**

Note: To sum up. A renode instance runs the unmodified firmware. Bindings turn pins, ADC channels and RAM variables
into signals, and their units must match the model. The macro step and the sync quantum are different times. The
console, fault scenarios and GDB show what the firmware really does. Next time: sensors, encoders and buses.
