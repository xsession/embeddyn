# Lecture 10 homework: the cook changes their mind

`oven-homework.yaml` runs the oven of the lecture from its drawing, with a new button script (`buttons.csv`): BAKE at
0.5 s, then **TOAST at 1.5 s while it bakes**, BAKE again at 3.5 s, and the door opened at 4.5 s (in the middle of
that bake) and closed at 5.0 s.

The new requirement: a cook who pressed BAKE and changes their mind presses TOAST, and the oven toasts for 1 s
instead of finishing the bake. The drawing `oven-homework.html` is a copy of the lecture's `oven.html`, and it ignores
TOAST while it bakes, so the bake runs its full 2.5 s.

## Task

1. Run the starter and read its metrics:

   ```bash
   embeddyn mechatronics run examples/lectures/10-states-hmi/homework/oven-homework.yaml -o oven.csv
   ```

   Which scenario checks fail, and by how much?

2. Open it in the Lab (`embeddyn lab examples/lectures/10-states-hmi/homework/oven-homework.yaml`), run it, open the
   **States** workspace with `oven-homework.html` and press **Follow the run**. Where is the machine when TOAST
   arrives, and which transitions could take it?

3. Change the drawing in the States workspace (or with `python -m chsm edit` in `externals/chsm`) and save it under
   the same name. Check it, then run the scenarios:

   ```bash
   (cd externals/chsm && python -m chsm check ../../examples/lectures/10-states-hmi/homework/oven-homework.html)
   embeddyn mechatronics verify examples/lectures/10-states-hmi/homework/oven-homework.yaml --check scenarios
   ```

4. Answer in two or three sentences each:
   - Which states does the machine leave and enter when TOAST switches it, and which entry and exit actions run? Why
     does the heater not go off at the switch?
   - There is more than one place the new transition can start from. Name two, and say what each does when TOAST is
     pressed while it is already toasting.
   - Suppose the door is opened while it toasts after the switch. Which arrow switches the heater off, and why did
     you not have to add one for the new path?

## What passes

| Scenario | Check |
|---|---|
| change-of-mind | in `toasting` from 1.6 s to 2.4 s; heater off from 2.6 s to 3.4 s; heater on 2.9 … 3.1 s in all (1 s of bake, 1 s of toast, 1 s of the second bake); exactly 1 beep; heater off while the door is open |

Hand in the changed drawing, the `verify` output and your answers.

The instructor's solution is in `solution/`.
