# 4 K cryostat with its firmware

A cryostat for a lab bench: vacuum vessel, one shield, a pulse tube cooler, and a sample of 200 g of copper on a strap.
An STM32L476 runs all of it. The firmware is real and runs in Renode; vacuum, cooler and sample are simulated.

One second of the run is five minutes of the cryostat.

## In the Lab

**Open ▾ › Complete projects › cryostat-with-firmware.yaml**, tick **real-time**, then **Run**.

| After | What happens |
|---|---|
| 0 s | the pumps start |
| about 1 s | the vacuum is good: the cooler starts |
| about 25 s | everything is cold, below 4 K |
| about 30 s | the sample is held at 10.00 K, with 0.28 W |

Then try this. The serial monitor **log** says what the firmware thinks of it.

- **target**: 40 K, then 5 K. The sample follows.
- **leak** to 20 mbar·l/s: vacuum lost. Cooler and heaters go off, the alarm comes on.
- **cooling water** to 45 °C: the compressor switches itself off, and the firmware gives the alarm.
- **switch** to 0: heaters warm everything up in about 20 s; then the pumps stop. This also clears a fault, once its cause is gone.

## Wires

| Pin | Goes to |
|---|---|
| PC0, PC1, PC2 | silicon diodes on shield, 4 K plate and sample: 10 µA each, amplifier x1.9, 0 to 3.3 V |
| PC3 | vacuum gauge, 0 to 10 V, through a divider to 0.3 of it |
| PB4 | switch: high is cold, low is warm |
| PB5 | fault contact of the compressor |
| PB0, PB1, PB2 | relays: pumps, compressor, alarm lamp |
| PA0 | sample heater, 10 W, PWM 1 kHz |
| PA1 | heaters that warm shield and plate, 200 W together, PWM 1 kHz |
| PA2 | log, 115200 baud |

## What the firmware does

`IDLE → PUMP → COOL → HOLD → WARM → IDLE`, and `FAULT` from each of them.

- The cooler starts only when the gauge has shown less than 1e-3 mbar for half a second.
- The heater is a PI controller. A piece of copper takes a thousand times more heat per kelvin at 100 K than at 4 K, so it has four
  settings, by temperature.
- A fault must last 0.3 s. The heaters go off at once.
- The pumps go on in `FAULT`: gas that froze on the cold walls comes off when they get warm.

Build it with `make` in `firmware/cryo-controller` (needs `arm-none-eabi-gcc`).

## For a real cryostat

1. Set `speed` in `cry_cal` to 1. It is 300 here, because the simulated cryostat runs 300 times faster.
2. Put the curve that came with your diodes into `curve[]`, and find the PI settings again: they depend on the mass and the strap.
3. Give the heaters a thermal fuse and the compressor its own interlock, both **without** software. This firmware is a
   beginning, not a safety device.
4. The drawings of this cryostat: the Lab's **Cryo** workspace, design **4 K cryostat for a lab bench**, tab **Drawings**.
