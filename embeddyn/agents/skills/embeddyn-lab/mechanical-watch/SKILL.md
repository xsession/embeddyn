---
name: mechanical-watch
description: Design a mechanical watch movement, set its rate, amplitude and power reserve, and check whether its parts are strong enough. Use for "design a watch", "why does my watch gain", "will this tooth or pivot hold".
version: 1.0.0
metadata:
  hermes:
    tags: [embeddyn, mechanics, watch]
    category: embeddyn-lab
---

# Design and check a mechanical watch

One tool does it: `watch`. It needs no open project. Lengths are mm, angles degrees.

## A new watch

1. `watch {"find": 28800, "reserve": 60}` looks for a train, fits the balance to the power and arranges the parts. Usual beats: 18000, 21600, 28800, 36000.
2. Read `numbers` and `notes`. A note names the `setting` that it is about.
3. Good values, lying flat and fully wound: amplitude 270 to 310°, rate near 0 s/day, beat error 0 ms.
4. Keep it: the same call with `"save": "my watch"`. It is then in the Lab's Watch workspace.

## Change one

`watch {"fields": true}` lists all settings with unit and limits. Never guess a name. Then:

watch {"name": "my watch", "settings": {"m_barrel": 0.154}, "then": ["fit", "arrange", "regulate"]}

- `settings` changes only this answer. To keep it, `save` it under a new name.
- After a change of teeth, modules or radii: `arrange`, or parts may touch. After a change of power or balance: `fit`, then `regulate`.
- To see a fault, set one of `unbalance`, `beat_error`, `stuck`, `dry`, `position`, `warm`.

## Is it strong enough?

watch {"name": "my watch", "strength": true}

Each part comes with its load, its highest stress and its safety, weakest first. Safety 2 means that it bears twice the load. Under 1 it is too weak, under 1.5 close to
its limit. A mainspring is worked to its limit: there 1 is usual. What helped in the example *Modern, 28 800*:

| Too weak | Change | Safety there |
|---|---|---|
| tooth of the barrel | `m_barrel` 0.14 to 0.154 | 1.13 to 1.37 |
| | or a thinner mainspring: `s_thick` 0.11 to 0.099. Less power: `fit` again | 1.13 to 1.39 |
| leaf of a pinion | the module of its pair, `m_barrel` | 1.64 to 2.02 |
| arms of the balance, in a knock | `b_arms` 3 to 4 | 1.82 to 2.42 |
| | or a lighter rim: `b_wide` 0.5 to 0.4. Then `fit` | 1.82 to 2.30 |
| pivots of the balance staff | `shock_proof` "spring": jewels that give way | |
| mainspring | a thicker arbor: `s_arbor` 1.25 to 1.375 | 1.05 to 1.20 |

If the answer says that the solvers are being built, go on with something else and ask again after some minutes. Do not invent the numbers.

## Say with the result

- What the metals bear, the force of a knock (`shock`, 3000 g) and the roundings are estimates, no data sheet.
- Rate and amplitude are simulated. Only a timing machine tells how a watch that was built goes.
- `files` writes the parts: .zip (STL), .step, .dxf, .svg, .csv (parts list), .wav (its ticking).
