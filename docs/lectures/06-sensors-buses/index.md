# Lecture 6 — Sensors, encoders and buses

What the firmware really measures: an encoder model between a DC motor and real STM32F4 firmware in Renode, the speed
estimate the firmware gets from it, and the other ways sensors and buses reach emulated firmware — SPI device
models, Renode's sensor chips, UART and CAN events.

<video controls preload="metadata" width="100%" src="video/lecture-06.mp4">
  <track kind="subtitles" srclang="en" label="English" src="video/lecture-06.vtt" default>
</video>

**Slides:** [HTML](slides.html) (arrow keys, `N` shows the notes) · [PDF](slides.pdf) ·
[source](https://github.com/xsession/embeddyn/blob/main/docs/lectures/06-sensors-buses/slides.md)

## You will learn

- the four ways a sensor reaches emulated firmware: an ADC channel, a timer's counter or encoder pins, an SPI device
  modelled in Python, and Renode's own I²C/SPI sensor models through a feed bridge;
- the encoder kinds of `encoders.py` (incremental, hall, absolute, sin/cos, resolver) and their resolution;
- how the speed is estimated from counts (difference, edge period, low-pass, PLL), and why it decides what the loop
  can do;
- why sampled pins alias, for encoders and for PWM, and how to avoid it;
- how sensor chips are added (`embeddyn mechatronics sensor new | try | add`), and how UART and CAN traffic becomes
  events;
- what `--mock` keeps and what it replaces.

**Needs:** Renode (`RENODE_BIN`) and the firmware built with
`make -C examples/mechatronics/firmware/motor-speed-control`; without them the project still runs with `--mock`.

## Example: a speed loop through an encoder

`examples/lectures/06-sensors-buses/encoder-speed.yaml` — the DC-motor loop of
`examples/mechatronics/dc-motor-renode.yaml` (its firmware, script and bindings, used by relative path): a PI at
1 kHz in the firmware, PWM on TIM1 CH1, the speed on ADC1 channel 0 at 100 counts per rad/s, set-point 8 rad/s. The
firmware no longer gets the true speed: a 500-line incremental encoder
(`embeddyn.mechatronics.plants:MotorEncoder`, preset `incremental_500`) with a PLL speed estimate (200 rad/s) sits in
between. The macro step is 1 ms, one PWM and control period.

```bash
make -C examples/mechatronics/firmware/motor-speed-control
embeddyn mechatronics run examples/lectures/06-sensors-buses/encoder-speed.yaml -o enc.csv
embeddyn mechatronics run examples/lectures/06-sensors-buses/encoder-speed.yaml --mock -o enc-mock.csv
embeddyn lab examples/lectures/06-sensors-buses/encoder-speed.yaml
```

| Metric | Renode 1.16.1 | `--mock` |
|---|---|---|
| `speed.overshoot` / `settling_time` (±2 % of 8 rad/s) | 3.8 % / 0.764 s | 5.4 % / 0.794 s |
| `true_speed.mean` (1.0 to 1.5 s) | 8.003 rad/s | 7.999 rad/s |
| `measured.min` / `max` (what the firmware reads) | 7.915 / 8.078 rad/s | 7.910 / 8.078 rad/s |
| `duty.min` / `max` | 0.715 / 0.733 | 0.714 / 0.735 |
| `current.peak` | 11.98 A | 11.99 A |

1.5 s of virtual time took about 8 s of wall time with Renode, Renode's start included, and 1.3 s with `--mock`. With a 0.5 ms macro step the
firmware's 1 kHz PWM, read as `gpio_duty` per step, came out as 1.0 and 0.43 in turn (mean 0.72): half a PWM period
per exchange aliases. One step per period does not.

**Graded with `--mock`.** `--mock` replaces every firmware, electrical and mechanical instance with embeddyn's
built-in stand-ins. This project uses those stand-ins as its motor on purpose (`backend: mock`, as
`dc-motor-renode.yaml` does), and its encoder is an environment-domain instance, which `--mock` keeps. So under
`--mock` only the firmware changes: to a PI with the firmware's gains (0.12 per rad/s, 0.8 per rad) on the same
signals, `firmware.measured_velocity` in and `firmware.pwm_duty` out. `tests/lectures` runs the example, the starter
and the solution that way; with Renode they give the same verdicts (table above, and the homework below).

## Homework: a cheap encoder

`examples/lectures/06-sensors-buses/homework/` — the motor gets the 11-pulse magnetic encoder of a small gearmotor
(44 counts a turn). Sampled every millisecond, one count is 0.143 rad and 143 rad/s, so with the difference method
the firmware reads 0 or 142.8 rad/s and the loop chatters (`true_speed.mean` 9.37 rad/s with `--mock`, 9.60 rad/s with
Renode). Keep the encoder and choose its speed estimate until
`embeddyn mechatronics verify … --check scenarios --mock` passes. The task is in the folder's `README.md`; a solution
for instructors is in `homework/solution/`.

## Read more

- [Tutorial 5: arm joint with SPI and I²C sensors](../../tutorials/arm-joint-sensors.md)
- [Renode firmware-in-the-loop](../../reference/renode.md) — quadrature encoders, SPI and I²C sensors, CAN, UART
- [Theory: firmware emulation](../../theory/firmware.md) — the sensor paths
- [Add an SPI sensor model](../../guides/spi-device.md) and [Sensor chips and CHSM device modules](../../reference/sensor-chips.md)
- [Multi-board buses, radios and the analyzer](../../reference/multiboard-comms.md) and
  [a UART network of many MCUs](../../guides/uart-network.md)
