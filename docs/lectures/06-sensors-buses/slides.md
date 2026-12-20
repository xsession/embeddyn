---
lecture: 6
title: Sensors, encoders and buses
subtitle: What the firmware really measures, and how it gets there
intro: >
  Welcome to lecture six. A controller never sees the plant itself, only what its sensors report: counts, words,
  voltages and frames on a bus. In this lecture you put an encoder between a motor and real firmware, see why its
  resolution and its speed estimate matter, and meet the ways embeddyn feeds sensors and buses into Renode.
---
# What the firmware really measures

- Not the angle: a **count**, a **word**, a **voltage**, a **frame**
- Each has a resolution, a delay and its own errors
- The loop can only be as good as its **measurement**
- In co-simulation: model the sensor between the plant and the firmware

Note: The firmware never sees the shaft. It sees a counter in a timer, a word read over SPI, a voltage on an ADC pin
or a frame on a bus. Each of these has a resolution, a delay and errors of its own, and the control loop can only be
as good as what it measures. So in co-simulation the sensor gets its own model, between the plant and the firmware.

---
# Four ways into the firmware

| Path | Binding | Cost |
|---|---|---|
| analog sensor | `adc` input: a channel's value | negligible |
| quadrature encoder | `sysbus` write into the timer's CNT, or `quadrature` pins | negligible |
| SPI device modelled in Python | `spi:` option, `ExternalControlSPIPeripheral` | one round trip per byte |
| Renode's own I²C/SPI sensor model | `sysbus` float32 into a feed bridge | negligible |

- SPI and CAN need Renode ≥ 1.17 (`api: message`)

Note: There are four ways to get a sensor into the firmware. An analog sensor is an ADC channel's value. An encoder
can write its count into the timer's counter register, or toggle the A and B pins edge by edge. An SPI device can be
a Python model that answers every byte the firmware clocks out. And Renode's own sensor models are fed through a small
bridge on the system bus.

---
# Encoders: encoders.py

| Kind | Example preset | Counts a turn | Resolution |
|---|---|---|---|
| incremental | `incremental_500` (500 lines, ×4) | 2000 | 3.14 mrad |
| incremental on a gearmotor | `gearmotor_hall_11` (11 × 4 × 30) | 1320 | 4.76 mrad |
| hall | `hall_bldc_4pp` | 24 | 262 mrad |
| absolute | `absolute_14bit` (SPI) | 16384 | 0.38 mrad |
| sin/cos | `sincos_512`, 12-bit ADC | 524288 | 0.012 mrad |

`embeddyn.mechatronics.plants:MotorEncoder`: angle in; position, speed, count, A/B/Z, U/V/W, sin/cos out

Note: The encoder models are in encoders dot py. Incremental encoders count lines, four counts a line. Hall sensors
give six states an electrical turn. Absolute encoders give a word of so many bits, and sin cos encoders are
interpolated by an ADC. The table shows counts a turn and resolution, computed by the module. The MotorEncoder part
takes the true angle and gives what a controller reads.

---
# Speed from counts

| Method | `speed_method` | Good at | Weak at |
|---|---|---|---|
| difference (M) | `difference` | high speed | low speed: one count = 2π / (counts · Ts) |
| edge period (T) | `period` | low speed | no edge for `timeout`: reads 0 |
| low-pass | `filtered` (`tau`) | noise | lag |
| tracking observer | `pll` (`bandwidth`) | servo drives | needs counts to track |

11 lines × 4, sampled every 1 ms: **0.143 rad a count, 143 rad/s a count**; 56 edges a second at 8 rad/s

Note: A speed comes from the counts once a sample. The difference method divides the change of count by the sample
time, so one count is a fixed speed step. For eleven lines counted four times and a one millisecond sample, one count
is a hundred and forty three radians per second. The period method times the edges instead. A filter and a tracking
observer smooth the steps but add lag.

---
# The example: encoder between motor and firmware

```yaml
encoder:
  domain: environment          # a sensor; --mock keeps environment instances
  model: embeddyn.mechatronics.plants:MotorEncoder
  options:
    backend: python
    parameters: {preset: incremental_500, speed_method: pll, bandwidth: 200.0, period: 0.001}
    inputs: {angle: mechanical.position}
    outputs: {speed_estimate: encoder.speed, a: encoder.a, b: encoder.b, z: encoder.z}
couplings:
  - {source: encoder.speed, target: firmware.measured_velocity, delay_steps: 1}
```

- Firmware: `motor-speed-control.elf` on an STM32F4, PI at 1 kHz, speed on ADC1 ch0 (100 counts per rad/s)

Note: The example is the DC motor speed loop with real STM32F4 firmware. The firmware reads its speed on an ADC
channel, a hundred counts per radian per second, and drives a one kilohertz PWM. Between the shaft and that ADC sits
a five hundred line encoder with a tracking observer, updated once a millisecond. The set point is the firmware's
own, eight radians per second.

---
# Results: real firmware and --mock

| Metric | Renode | `--mock` |
|---|---|---|
| `speed.overshoot` / `settling_time` | 3.8 % / 0.764 s | 5.4 % / 0.794 s |
| `true_speed.mean` (1.0 to 1.5 s) | 8.003 rad/s | 7.999 rad/s |
| `measured` min / max | 7.915 / 8.078 rad/s | 7.910 / 8.078 rad/s |
| `duty` min / max | 0.715 / 0.733 | 0.714 / 0.735 |

- `--mock` changes only the firmware: a PI with the same gains (0.12, 0.8)

Note: With the real firmware the speed settles in about three quarters of a second and holds eight radians per
second. The firmware sees the estimate within eight hundredths of the set point, and its duty stays between zero
point seven one and zero point seven four. With mock, only the firmware is swapped for a PI with the same gains, and
the numbers agree closely.

---
# The Lab

![The encoder speed loop in the Lab: firmware, motor, encoder, scope and logic analyser](lab.png)

`embeddyn lab examples/lectures/06-sensors-buses/encoder-speed.yaml`

Note: In the Lab the encoder is a part of its own, between the motor's shaft and the firmware, and its parameters are
in the inspector. The scope shows the true speed, the
speed the firmware reads, its duty and the current. The logic analyser shows the encoder's A, B and Z levels at the
end of each step.

---
# Pins alias, counts do not

- 500 lines at 8 rad/s: **2546 edges a second, 2.55 an exchange of 1 ms**
- The A/B levels at step ends **alias**: give the firmware the **count** (CNT register), or the `quadrature`
  binding that toggles every edge at its own time
- The same with PWM: a 0.5 ms macro step on a 1 kHz PWM read the duty as **1.0, then 0.43** (mean 0.72)
- So this example exchanges every **1 ms**: one PWM period, one control period

Note: Sampled pins alias. Five hundred lines at eight radians per second make two and a half edges every exchange,
so the A and B levels the analyser shows are not what a counter would count. Give the firmware the count instead, or
use the quadrature binding. The same happens to PWM: with half millisecond steps, the duty came out as one, then
zero point four three. One millisecond steps fix it.

---
# SPI and I²C sensors

```yaml
spi:                                   # Renode >= 1.17
  - peripheral: sysbus.spi1.abs_encoder
    device: as5047p                    # spi_devices.py: frames, parity, error flags
    inputs: {angle: arm.angle}
    outputs: {frames: mcu.abs_frames, errors: mcu.abs_errors}
```

```yaml
- signal: motor.winding_temperature    # Renode's AS6221 on I2C1, through the feed bridge
  endpoint: {object: sysbus, property: sysbus, address: 0x5F000000, float32: true, direction: input}
```

![Tutorial 5: firmware, AS5047P on SPI and AS6221 on I2C](../../images/tutorial-arm-firmware.png)

Note: An SPI sensor can be a Python model: every byte the firmware's driver clocks out becomes an event, and the
AS5047P model answers it with framing, parity and error flags. An I2C sensor uses Renode's own model of the chip, and
a float written to a feed bridge sets its temperature. Tutorial five uses both on an arm joint.

---
# Sensor chips: model and driver

```bash
embeddyn mechatronics sensor new TMP102 -c temperature:degC:-40:125 --address 0x48 --kind word -o work/tmp102
embeddyn mechatronics sensor try work/tmp102      # the driver against the model
embeddyn mechatronics sensor add work/tmp102      # into Renode's tree and CHSM's sensor module
```

- Each chip: a **Renode model** from the data sheet, a **CHSM driver**, and a bench that checks one against the other
- 228 chips in the sensor machine's list (`sensor_chips.h`)
- `new` writes `TMP102.cs`, `tmp102.c`, `cases.py`, with every missing fact marked `TODO(data sheet)`

Note: For sensor chips, embeddyn keeps two halves that check each other: a Renode model written from the data sheet,
and a driver in the CHSM sensor machine. The bench sets values in the model and the firmware must read them back.
The sensor new command writes a model, a driver and test cases to fill in. Try runs the bench, and add puts them in
place.

---
# Buses: UART and CAN as events

- **UART**: a console line is an event with its virtual time (`uarts:`); text goes back in
- **CAN** (Renode ≥ 1.17): every frame an event, fields decoded into signals

```yaml
can:
  bus: extcan
  signal: mcu.can
  fields:
    - {signal: mcu.can_setpoint_deg, id: 0x101, offset: 0, format: "<h", scale: 0.01}
```

- Shared buses with other boards, restbus nodes, cable and noise models: `comms.can`, `comms.serial`

Note: Buses carry events, not continuous values. A UART line or a CAN frame is published with its virtual time, and a
CAN field can be decoded into an ordinary signal. Several boards can share one bus, with a model of the cable, the
arbitration and the noise in between. The multi board reference shows CANopen nodes, RS-485 and the analyzer.

---
# What --mock does here

- `--mock` replaces **every** firmware, electrical and mechanical instance with a built-in stand-in
- This project uses those stand-ins as its motor on purpose (`backend: mock`)
- The encoder is an **environment** instance: `--mock` keeps it
- So under `--mock` only the firmware changes: a PI on `firmware.measured_velocity` → `firmware.pwm_duty`

Note: Mock mode swaps every firmware, electrical and mechanical instance for a built in stand in. This project is
built so that this is meaningful. Its motor already is the built in electrical and mechanical model, and its encoder
is an environment instance, which mock leaves alone. So only the firmware changes, to a PI with the same gains and the
same signal names. The lecture's tests grade it that way.

---
# Homework

**A cheap encoder** — `examples/lectures/06-sensors-buses/homework/`

- The motor now has an **11-pulse** gearmotor encoder: 44 counts a turn
- With the difference method the speed reads **0 or 143 rad/s**, and the duty chatters from limit to limit
- Keep the encoder; choose the **speed estimate** until `verify --check scenarios --mock` passes

Note: Your homework is the same loop with a cheap encoder, eleven pulses a turn. With the difference method the
firmware reads either zero or a hundred and forty three radians per second, and the duty chatters from one limit to
the other. You may not change the encoder. Choose how the speed is estimated, until every check passes.

---
# Summary

- The firmware sees **counts, words, voltages and frames**: model the sensor
- Resolution and speed method decide what the loop can do
- Sampled **pins alias**: give counts, or exchange once a period
- SPI device models, feed bridges, CAN and UART events bring buses in
- Next: **Lecture 7 — boards, parts and pins**

Note: To sum up. The firmware sees counts, words, voltages and frames, so the sensor needs its own model. Its
resolution and the speed method decide what the loop can do. Sampled pins alias, so give the firmware counts, or
exchange once a period. Device models, feed bridges and bus events bring the rest in. Next time: boards, parts and
pins.
