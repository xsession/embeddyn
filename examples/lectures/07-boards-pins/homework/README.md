# Lecture 7 homework: find the real pins

`nucleo-pins-homework.yaml` is the NUCLEO-L476RG of the lecture, but its two bindings were written by hand from a quick
look at the board:

- "LD2 is the Arduino header's D13", so the LED was bound to `gpioPortA` pin 13;
- "B1 gives 1 when pressed", so the button was bound without `invert`.

Both are wrong. The firmware is fine: the same demo as in the lecture. You need Renode (`RENODE_BIN`); `--mock`
cannot grade this homework, because it replaces the board with a stand-in that has no pins.

## Task

1. Run the starter's checks and read which fail:

   ```bash
   embeddyn mechatronics verify examples/lectures/07-boards-pins/homework/nucleo-pins-homework.yaml --check scenarios
   ```

2. Run it in the Lab (`embeddyn lab examples/lectures/07-boards-pins/homework/nucleo-pins-homework.yaml`) and read the
   console. When does the firmware say `button pressed`, and when `button released`? Compare with the finger's signal
   on the logic analyser (A).

3. Find where LD2 and B1 really are, and whether B1 is active high or low. Any of these tells you: the board's user
   manual, the table in `docs/guides/dev-boards.md`, the board list in `embeddyn/mechatronics/devboards.py`, or the
   NUCLEO-L476RG part in the Lab's *Dev boards* list (its LED and button parts are labelled with their pins).

4. Fix the two `inline_bindings` and run the checks again until every scenario passes.

5. Answer in two or three sentences each:
   - What is "D13" on this board, and what is port A's pin 13 on an STM32L476 used for?
   - With the button bound without `invert`, why did the LED stay on while nobody touched B1, and blink while the
     finger pressed it?
   - The `never-pressed` scenario sets the parameter `finger.amplitude` to 0. With the LED fixed but the button still
     bound without `invert`, what do its two checks read, and why?

## What passes

| Scenario | Check |
|---|---|
| nominal (B1 held 1.0 … 1.8 s) | at least 2 blinks before 1.0 s, LD2 on 20…80 % of that time, LD2 on all the time B1 is held |
| never-pressed (`finger.amplitude: 0`) | at least 5 blinks before 1.0 s, LD2 on 20…80 % of the time from 1.05 to 1.8 s |

Hand in the corrected `inline_bindings:`, the `verify` output and your answers.

The instructor's solution is in `solution/`.
