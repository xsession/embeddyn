---
name: read-results
description: Read an embeddyn run and report it honestly, or compare two runs. Use for "what does the run show", "is it better now", "summarise the results".
version: 1.0.0
metadata:
  hermes:
    tags: [embeddyn, simulation, mechatronics]
    category: embeddyn-lab
---

# Read and report results

1. `status` must be `done`. `stopped` or `error`: the numbers are only part of the run. Say so.
2. `metrics` are worked out from all samples: use them before your own reading of samples. `null` means "did not happen", for example
   never settled. It is not 0.
3. `signals` gives first, last, smallest, largest and mean value. `stays at` means that it never moved: often a missing wire.
4. For *when* something happens: `read_run` with `signals`, `start`, `end` and `points`. Samples are a few points of many, so a short peak can
   lie between them; the largest value of the whole stretch is in `max`.

## Compare two runs

`run_list` gives ids, `run_compare {"first": ..., "second": ...}` shows what was changed in the project, how each metric moved, and
which signals differ most. Check `changed_in_the_project` first: if more than one thing was changed, no single one can be named as the reason.

## The report

- The answer to the question in the first sentence, with its number and unit.
- Then what was run: the values that matter, simulated time.
- Then what was not looked at, and what is only assumed (friction, supply, load).
- Two or three digits are enough: 0.117 s, not 0.11700000000000001 s.
- A simulation is no measurement. Say "in the simulation".
