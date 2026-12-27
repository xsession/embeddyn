---
name: find-faults
description: Find out why an embeddyn run fails or gives a result that cannot be right. Use for errors, NaN, values that explode, signals that stay at zero.
version: 1.0.0
metadata:
  hermes:
    tags: [embeddyn, simulation, mechatronics]
    category: embeddyn-lab
---

# Find the fault

Work from the outside in. Do not change anything before you know the reason.

## 1. The run ended in an error

1. Read `error_in_run` to its end: the last part names the cause.
2. `project_check`. Repair its errors first.
3. The message names a part? `project_show {"part": "<name>"}`: are the model, the parameters and the wires what they should be?
4. Nothing helps? `docs_search` with three words of the message.

## 2. It runs, but the result is wrong

Follow the signal from its source to where it goes wrong, with one `read_run` for all of them:

`read_run {"signals": ["target.value", "pi.command", "motor.current", "motor.speed"], "points": 10}`

The first signal in the chain that is wrong shows where to look: the fault is in the part that makes it, or in one of that part's inputs.

| Seen | Usual reason |
|---|---|
| a signal "stays at 0" | its input is not connected, the slider's value is 0, or the part is not driven |
| everything stays at the first value | the run is much shorter than what should happen |
| a value about 57 or 9.5 times too large or small | degrees and radians, or rpm and rad/s |
| the sign is wrong, the loop runs away | feedback with the wrong sign: `gain` -1 on one wire, or the wires of target and measured swapped |
| "no number", or 1e20 and more | the step is too long: `step_seconds` ten times smaller; the same answer again means a wrong model |
| saw-tooth between two limits | the gain of the controller is far too high |
| the command stays at its limit | the actuator is too weak for the task |

## 3. Prove the reason

Change **one** thing, run again, and compare with `run_compare`. Better: `project_undo` must bring the fault back.
Then tell the user the reason, the change, and the number before and after.

## 4. Is the simulation itself exact enough?

Halve `step_seconds` and run again. If the results move by more than a few percent, the step was too long.
