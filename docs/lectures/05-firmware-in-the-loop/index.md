# Lecture 5 — Firmware in the loop

Real firmware in Renode: an unmodified STM32L476 ELF closes the loop around a hobby RC servo modelled in Python. Its
pins, ADC channels and RAM variables are bound to signals, its console prints telemetry, and fault scenarios check
its stall monitor.

<video controls preload="metadata" width="100%" src="video/lecture-05.mp4">
  <track kind="subtitles" srclang="en" label="English" src="video/lecture-05.vtt" default>
</video>

**Slides:** [HTML](slides.html) (arrow keys, `N` shows the notes) · [PDF](slides.pdf) ·
[source](https://github.com/xsession/embeddyn/blob/main/docs/lectures/05-firmware-in-the-loop/slides.md)

## You will learn

- how a **renode** instance runs an unmodified firmware ELF, and what its `.resc` script does;
- how **bindings** turn a timer pin, a GPIO, an ADC channel or a RAM variable into a signal, and why their units
  (`scale`) matter;
- the difference between the **macro step** and Renode's **sync quantum**;
- how to read the firmware's **UART console** as events, and test its fault handling with **fault scenarios**;
- what `--mock` does to a firmware instance;
- how to **debug** the emulated firmware with GDB and cortex-debug while the co-simulation runs.

**Needs:** Renode (`RENODE_BIN`; see [Build Renode with custom cores](../../guides/build-renode.md)) and an
`arm-none-eabi-gcc` for Cortex-M4 to build the firmware.

## Example: an RC servo under STM32L476 firmware

`examples/lectures/05-firmware-in-the-loop/rc-servo.yaml` — the firmware, the Renode script and the bindings of
`examples/mechatronics/rc-servo-l476.yaml`, used by relative path; the servo is
`embeddyn.mechatronics.plants:RCServo` and an operator profile (CSV) turns the command pot to +45°, −45° and +30°,
with a 0.3 N·m load from 1.5 s. One macro step is 1 ms; the firmware's servo frame is 20 ms.

```bash
make -C examples/mechatronics/firmware/rc-servo-l476      # rc-servo-l476.elf
export RENODE_BIN=/path/to/renode
embeddyn mechatronics run examples/lectures/05-firmware-in-the-loop/rc-servo.yaml -o servo.csv
embeddyn lab examples/lectures/05-firmware-in-the-loop/rc-servo.yaml
```

Measured with Renode 1.16.1 (the custom-cores build), 2.5 s of virtual time in about 13 s of wall time:

| Metric | Value |
|---|---|
| `move_up.overshoot` / `settling_time` (±5 % of 45°) | 2.8 % / 0.169 s |
| `move_down.overshoot` / `settling_time` | 0.87 % / 0.256 s |
| `loaded_hold.mean` (target 30°, 0.3 N·m) | 29.64° |
| `trim.mean` (the firmware's trim at the end) | 1.55° |
| `current.peak` | 2.26 A |
| `fault_trip.time`, feedback pot stuck at 1.2 s | 1.70 s |

The console (`mcu.console`) prints a line every 100 ms, for example `t=2300 sp=3000 fb=2952 trim=147 pulse=1850
fault=0` at 2.281 s: values in 0.01°, the pulse in µs.

**Real Renode only.** `--mock` replaces every firmware, electrical and mechanical instance with embeddyn's built-in
stand-ins (`embeddyn/mechatronics/factory.py`, `adapters/mock.py`): the firmware becomes a PI controller on the
fixed signals `firmware.target_velocity`, `firmware.measured_velocity` and `firmware.pwm_duty`, and the servo a
generic shaft on `mechanical.*` signals. Nothing of this project would be left (the servo angle stays at 0 and every
check fails), so its `metadata.lecture` says `mock: false` and `skip_unless: EMBEDDYN_LECTURE_RENODE`:
`tests/lectures` runs the example, the starter and the solution against real Renode when that variable is set, and
skips them otherwise.

```bash
EMBEDDYN_LECTURE_RENODE=1 RENODE_BIN=/path/to/renode python -m pytest tests/lectures -k 05-
```

## Homework: bind the servo on a new bench

`examples/lectures/05-firmware-in-the-loop/homework/` — the same servo with its bindings written out in the project
(`inline_bindings`), and two of them are wrong. Find them with the console, the scope and the firmware's pin list, fix
them, and make `embeddyn mechatronics verify … --check scenarios` pass (needs Renode, as the example). The task is in
the folder's `README.md`; a solution for instructors is in `homework/solution/`.

## Read more

- [Tutorial 4: firmware in the loop, RC servo](../../tutorials/rc-servo-firmware.md) and the
  [RC servo firmware reference](../../reference/rc-servo-l476.md)
- [Renode firmware-in-the-loop](../../reference/renode.md) — binding kinds, UART consoles, project options
- [Bind firmware variables](../../guides/firmware-bindings.md) — calibration and telemetry structs in RAM
- [Theory: firmware emulation](../../theory/firmware.md) and [fault injection](../../reference/faults.md)
- [Debug emulated firmware with cortex-debug](../../guides/debug-firmware-cortex-debug.md)
