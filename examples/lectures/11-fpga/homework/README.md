# Lecture 11 homework: an FPGA update that broke the LEDs

`fpga-spi-homework.yaml` is the board of the lecture with a new FPGA design: version 1.1 of the SPI register bank
(`hdl/spi_bridge.v`, described by `design.json` in this folder). It adds a brightness register for the LEDs, a PWM
duty, and its author rearranged the register map on the way. The firmware in the MCU's flash was **not** changed, and
it cannot be rebuilt here (it needs the TI compiler). Since the update the walking light no longer shows: the FPGA's
LEDs stay dark.

Needs Renode with the C2000 core, Verilator and Yosys, as the lecture's example; there is no `--mock` for it.

## Task

1. Run the starter's checks and read which ones fail:

   ```bash
   embeddyn mechatronics verify examples/lectures/11-fpga/homework/fpga-spi-homework.yaml --check scenarios
   ```

   Which checks fail, and which still pass? What does that tell you about the SPI link itself?

2. Open it in the Lab (`embeddyn lab examples/lectures/11-fpga/homework/fpga-spi-homework.yaml`), run it and read the
   firmware's console in the serial monitor. Does the firmware think anything is wrong?

3. Find the cause. You need three sources:
   - the firmware: `examples/mechatronics/firmware/devboards/boards/f28069_fpga.c` (the register `enum`, `fpga_write`,
     `fpga_read` and the main loop);
   - the frame format at the top of `hdl/spi_bridge.v`;
   - the design's register map, its read multiplexer and its write decoder in `hdl/spi_bridge.v`.

4. Fix the design, not the firmware, so the unchanged firmware works again and the brightness register is kept.
   Check it:

   ```bash
   embeddyn mechatronics verify examples/lectures/11-fpga/homework/fpga-spi-homework.yaml --check scenarios
   ```

   The model is rebuilt when the Verilog changes (a few seconds), then taken from the cache.

5. Answer in two or three sentences each:
   - The firmware writes the LED pattern, reads it back and prints `MISMATCH` when they differ. Why did it print no
     `MISMATCH` with version 1.1? What would a better self-test check?
   - What is the brightness right after reset, and what would the LEDs look like if the firmware wrote `0x10` to the
     brightness register?
   - After your fix, which version does the firmware print, and why does the firmware not care?

## What passes

| Scenario | Check |
|---|---|
| nominal | LED 0 lit by 0.4 s, LED 1 by 0.65 s, LED 2 by 0.9 s; `irq` stays low |
| button-held-at-power-on (btn0 = 1) | `irq` goes high and is cleared by 0.5 s; LED 2 lit by 0.9 s |

Hand in the changed lines of `hdl/spi_bridge.v`, the `verify` output and your answers.

The instructor's solution is in `solution/`.
