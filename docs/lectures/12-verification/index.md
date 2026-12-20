# Lecture 12 — Verification, tuning and deployment

Is the model right, are the gains good for every unit, and how does the work leave your computer: energy balance,
convergence, golden files and scenarios; `tune`, `tolerance` and `estimate`; FMU export, debugging and the
standalone program.

<video controls preload="metadata" width="100%" src="video/lecture-12.mp4">
  <track kind="subtitles" srclang="en" label="English" src="video/lecture-12.vtt" default>
</video>

**Slides:** [HTML](slides.html) (arrow keys, `N` shows the notes) · [PDF](slides.pdf) ·
[source](https://github.com/xsession/embeddyn/blob/main/docs/lectures/12-verification/slides.md)

## You will learn

- how `verify` checks a model: the **energy balance**, step-size **convergence**, a **golden** waveform and a
  **scenario** matrix with tolerance corners and injected faults;
- how to set a check's tolerance so it catches the mistakes it exists for, and how to read a convergence order;
- how `tune` picks gains against an objective and constraints (**Nelder–Mead**, **CMA-ES**);
- how `tolerance` turns part spreads into a **yield** (Monte Carlo) and names the culprit (**Sobol** indices);
- how `estimate` fits parameters to a bench test, how a plant becomes an **FMU**, how to debug a failing run, and
  what the **standalone program** brings.

**Needs:** the Python package only ([installation](../../getting-started/installation.md)); `embeddyn[fmi]` for the
FMU commands.

## Example: the fan, verified

`examples/lectures/12-verification/fan-verified.yaml` — the fan of [lecture 1](../01-cosimulation/index.md) with every
physical value a project parameter (`motor.r`, `motor.j`, `motor.supply`, …) and no dry friction, so every loss is a
product the energy check can name. The gains come from the tuning spec in `specs/`.

```bash
embeddyn mechatronics verify examples/lectures/12-verification/fan-verified.yaml -o verify.json
embeddyn mechatronics tune examples/lectures/12-verification/specs/tune-fan.yaml --workers 4 -o tune.json
embeddyn mechatronics tune examples/lectures/12-verification/specs/tune-fan.yaml --workers 4 --method cmaes -o tune-cma.json
embeddyn mechatronics tolerance examples/lectures/12-verification/specs/tolerance-fan.yaml --workers 4 -o tol.json
embeddyn lab examples/lectures/12-verification/fan-verified.yaml
```

`verify` runs all four checks in about 4 s and exits with 0:

| Check | Value |
|---|---|
| energy: supplied / residual | 3.760 J / −0.0037 J = 0.10 % (tolerance 0.5 %) |
| energy: copper, friction, load, stored | 1.017 J, 0.237 J, 2.390 J, 0.120 J |
| energy with the `friction` sink left out | 6.2 % (fails) |
| convergence: change from h/2 to h/4, speed / current | 0.17 % / 1.37 % (tolerance 2 %); observed order −0.62 / −0.31 |
| the same with `delay_steps: 0` | 0.07 % / 0.59 %; order 1.01 / 1.06 |
| golden: 81 samples, largest difference | 0 |
| scenario nominal: overshoot, settling, current peak | 0.2 %, 0.017 s, 5.48 A |
| scenario low-battery (10.8 V), hot-winding (2.62 Ω): settling | 0.019 s, 0.034 s |
| scenario tacho-reads-low (gain 0.9 from 0.6 s): top speed | 444.7 rad/s (limit 450) |

The convergence order is negative because the controller samples at the macro step and reads the speed one step
late: a finer step makes a faster controller, not a more accurate one. With no delay the order is 1.

`tune` (4 workers), from lecture 1's gains:

| | Start | Nelder–Mead | CMA-ES |
|---|---|---|---|
| `ctl.kp`, `ctl.ki` | 0.002, 0.05 | 0.00232, 0.300 | 0.00193, 0.265 |
| objective (ITAE + 0.01 × current RMS) | 0.740 | 0.0165 | 0.0187 |
| overshoot, settling time | 0 %, 0.202 s | 0.11 %, 0.017 s | 1.0 %, 0.017 s |
| runs, wall time | | 66, 9.8 s | 37, 6.1 s |

`tolerance` (200 Latin hypercube samples and 448 Sobol runs, 62 s with 4 workers): yield **98.5 %** (95 % interval
95.7–99.5 %); the only failures are a current peak above 6 A, in units with a low winding resistance and a high
supply. The largest total Sobol indices: overshoot ← blade inertia (0.85), current peak ← resistance (0.47) and supply
(0.47), speed under load ← load torque (0.66).

Beyond the example, with the repository's own estimation spec and the motor model:

```bash
embeddyn mechatronics estimate examples/mechatronics/estimation/dc-motor.yaml -o est.json
embeddyn mechatronics fmu-export embeddyn.mechatronics.motors:DCMotor --name FanMotor -p coulomb=0 -o dist/
embeddyn mechatronics fmu-check dist/FanMotor.fmu
embeddyn mechatronics run examples/lectures/12-verification/fan-verified.yaml \
  --fault '{signal: controller.measured, type: gain, gain: 0.9, start: 0.6}'
```

`estimate` gave the resistance as 2.4003 Ω (95 %: 2.3984–2.4021) with a reduced χ² of 0.96, in 37 runs and 5.6 s;
the FMU is FMI 3.0 with state save and restore, and `fmu-check` finds it valid.

## Homework: a fan for a harsher product

`examples/lectures/12-verification/homework/` — the fan gets a bigger blade, a 5.5 A driver and a −20 to 100 °C
range. The lecture's gains, tuned at nominal, fail the cold-winding corner (current peak 6.27 A) and the heavy-blade
corner (overshoot 5.6 %). Use `tune` (the spec in `homework/specs/`) to find gains that pass all five corners with
`embeddyn mechatronics verify … --check scenarios`, and report the yield with the tolerance spec. The task is in the
folder's `README.md`; a solution for instructors is in `homework/solution/`.

## Read more

- [Tutorial 10: verifying a model](../../tutorials/verification.md) and [theory: model verification](../../theory/verification.md)
- [Tutorial 7: tuning](../../tutorials/tuning.md) and [theory: optimisation](../../theory/optimisation.md)
- [Tutorial 8: tolerances and yield](../../tutorials/tolerance.md) and [theory: uncertainty and sensitivity](../../theory/uncertainty.md)
- [Tutorial 9: estimating parameters](../../tutorials/estimation.md) and [theory: parameter estimation](../../theory/estimation.md)
- [Instances and FMUs](../../tutorials/instances-and-fmus.md) and [FMI co-simulation](../../theory/fmi.md)
- [Debug emulated firmware with cortex-debug](../../guides/debug-firmware-cortex-debug.md)
- [Standalone program](../../getting-started/standalone.md) and the [command line](../../reference/cli.md)
