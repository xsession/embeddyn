# Lecture 5 homework: bind the servo on a new bench

`rc-servo-homework.yaml` is the RC servo of the lecture on a new test bench. Its bindings are not taken from the
example's bindings file; they are written out in the project, under `inline_bindings:` of the `mcu` instance. Two of
them are wrong. The firmware is fine: it is the same `rc-servo-l476.elf`.

You need Renode (`RENODE_BIN`) and the firmware (`make -C examples/mechatronics/firmware/rc-servo-l476`). `--mock`
cannot grade this homework: it replaces the firmware and the servo with stand-ins.

## Task

1. Run the starter's checks and read which fail:

   ```bash
   embeddyn mechatronics verify examples/lectures/05-firmware-in-the-loop/homework/rc-servo-homework.yaml --check scenarios
   ```

2. Run it in the Lab (`embeddyn lab examples/lectures/05-firmware-in-the-loop/homework/rc-servo-homework.yaml`) and
   read the console: what does the firmware think the command (`sp=`) and the feedback (`fb=`) are, in 0.01°? What
   does `fault=` say, and does the fault LED part agree?

3. Find the two wrong bindings. The firmware's pin list is at the top of
   `examples/mechatronics/firmware/rc-servo-l476/main.c`; the binding kinds and the unit of Renode's STM32 ADC models
   are in `docs/reference/renode.md` (*Binding kinds*, *STM32 ADCs*). Which ADC model does
   `examples/mechatronics/renode/stm32l476-servo.repl` use?

4. Fix them and run the checks again until every scenario passes.

5. Answer in two or three sentences each:
   - With the first mistake, the servo went to about −80° and the firmware latched its fault. Work out from the
     firmware's formulas (`cmd = (adc / 4095 − 0.5) × 180`, limited to ±80°; the feedback from `fb_volts_at_zero`
     and `fb_volts_per_deg`) what it read, and why that trips the stall monitor.
   - After fixing only the first mistake, the stuck-pot scenario still fails, although the console shows
     `fault=1`. What does that tell you about a check that reads a pin?

## What passes

| Scenario | Check |
|---|---|
| nominal | `move_up.final_value` 43…47°, `move_up.settling_time` ≤ 0.3 s, the firmware's set-point 29.5…30.5° at the end, `loaded_hold.mean` 29…31° under 0.3 N·m, no fault trip |
| feedback-pot-stuck (stuck at 1.2 s) | the fault LED lights between 1.2 and 2.5 s |

Hand in the corrected `inline_bindings:`, the `verify` output and your answers.

The instructor's solution is in `solution/`.
