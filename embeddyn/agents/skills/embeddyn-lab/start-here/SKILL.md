---
name: start-here
description: How to work with embeddyn through its tools - the order of steps, the rules, and which skill fits which task. Read this first in every session.
version: 1.0.0
metadata:
  hermes:
    tags: [embeddyn, simulation, mechatronics]
    category: embeddyn-lab
---

# Working with embeddyn

embeddyn simulates firmware, electronics and mechanics together, step by step. A project is a set of **parts** (motor, controller,
board, slider, scope). Parts have **pins**; a **wire** goes from an output to an input. A **run** records every signal.

## Always in this order

1. `project_show`: is a project open, and what is in it? If none is open: `project_list` and `project_open`, or `project_new`.
2. Read the skill for the task (table below).
3. `part_search`, then `part_info` for the exact pins and parameters.
4. `part_add`, then `connect`. One step per call.
5. `project_check`. Repair every error. Read every warning.
6. `run`. Read `status` first, then the metrics, then the signals.
7. `project_save` if the user wants to keep it. (Inside the Lab the user saves; there is no save tool.)

## Rules

- **Never guess an id, a pin or a parameter.** `part_info` and `project_show` give them. Pins are written `part.pin`: `motor.speed`.
- **`ok: false` means nothing was changed.** Read `error`: it says what to do. Do not send the same call again.
- **Only numbers from a tool are results.** Never state a value that no run gave. If you did not run it, say so.
- **Units are in square brackets.** `[rad/s]` is not `[rpm]`: 100 rad/s are 955 rpm.
- **One change, one run.** Change two things at once and you will not know which one helped.
- Wrong step? `project_undo` takes the last change back.
- Stop when the task is done. Answer the user in a few sentences, with the numbers that matter.

## Which skill

| Task | Skill |
|---|---|
| build a machine or a circuit from parts | `build-a-project` |
| a whole machine from its CAD file and firmware settings | `import-a-machine` |
| a controller holds a speed, position or temperature; tune it | `control-loop` |
| a part that the catalog does not have | `python-plant` |
| real firmware on an emulated board, UART, CAN | `firmware-on-a-board` |
| a run ends in an error, or the result cannot be right | `find-faults` |
| say what a run shows, compare two runs | `read-results` |
| a mechanical watch: its train, rate, strength | `mechanical-watch` |

For anything else: `docs_search`, then `docs_read` with one section.
