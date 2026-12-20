---
lecture: 12
title: Verification, tuning and deployment
subtitle: Is the model right, are the gains good everywhere, and how does it leave your computer?
intro: >
  Welcome to the last lecture of the series on mechatronics co-simulation with embeddyn. In this lecture you check
  that a model is right, let the computer tune it, find out how many units will meet the spec, and take the model
  and the tools to other people.
---
# Can you trust the run?

| Question | Check |
|---|---|
| Does the model create or lose energy? | `verify --check energy` |
| Is the macro step small enough? | `verify --check convergence` |
| Did a change alter the waveforms? | `verify --check golden` |
| Does it meet the spec at every corner? | `verify --check scenarios` |
| Which gains are best, and do they hold over the parts' spread? | `tune`, `tolerance` |

Note: A co-simulation always gives numbers. This lecture is about whether to believe them. Four checks answer the
questions about the model itself: energy, step size, unintended changes, and the requirements at every corner. Two
more commands answer the questions about the design: which gains are best, and how many units will meet the spec
when every part varies.

---
# The example: lecture 1's fan, every value named

```yaml
parameters:
  ctl.kp: {value: 0.0023}          # from tune
  ctl.ki: {value: 0.3}
  motor.supply: {value: 12.0, unit: V}
  motor.r: {value: 2.0, unit: ohm}
  motor.l: {value: 6.0e-4, unit: H}
  motor.j: {value: 1.5e-6, unit: kg*m^2}
  motor.b: {value: 2.0e-6, unit: N*m*s/rad}
  load.torque: {value: 0.02, unit: N*m}
```

`examples/lectures/12-verification/fan-verified.yaml` — the motor reads `"@motor.r"`, `"@motor.j"`, …

Note: The example is the fan of lecture one, with one change that matters: every physical value is a project
parameter, and the motor refers to them with an at sign. Now the checks can use the same names, a scenario can
change a resistance, and the tuning and tolerance commands can vary them. Dry friction is set to zero, so every loss
is a product the energy check can write down.

---
# The energy balance

```yaml
energy:
  tolerance: 0.005
  sources: [{name: electrical_input, product: [motor.voltage, motor.current]}]
  sinks:
    - {name: copper,   product: [motor.current, motor.current, motor.r]}
    - {name: friction, product: [motor.b, motor.speed, motor.speed]}
    - {name: load,     product: [load.value, motor.speed]}
  storage:
    - {name: coil,  product: [0.5, motor.l, motor.current, motor.current]}
    - {name: rotor, product: [0.5, motor.j, motor.speed, motor.speed]}
```

| supplied | copper | friction | load | stored | residual |
|---|---|---|---|---|---|
| 3.760 J | 1.017 J | 0.237 J | 2.390 J | 0.120 J | −0.0037 J = **0.10 %** |

Note: The first law, over the whole run: what the supply puts in equals the copper loss, the friction loss, the work
on the load, and the change in what the coil and the rotor store. Each term is a product of signals and parameters.
Over point eight seconds the supply delivers three point seven six joules, and the terms account for all but a
tenth of a percent of it.

---
# Break it on purpose

| Change | Relative residual |
|---|---|
| none | 0.10 % — pass |
| `friction` sink left out (missing physics) | 6.2 % — fail |
| lecture 1's motor with dry friction (`coulomb: 0.005`), not in the balance | 25.6 % — fail |

- Set the tolerance **just above the known-good residual** (here 0.5 %)
- A loose tolerance hides exactly the mistakes the check exists for

Note: A check you have never seen fail proves little, so break it. Leave out the friction sink and the residual
jumps to six percent. Put back the dry friction of lecture one's motor without a term for it, and a quarter of the
energy is unaccounted for. Both fail at the tolerance of half a percent. The rule: set the tolerance just above the
residual of the model you trust.

---
# Convergence: halve the step, twice

| Signal | change from 0.25 to 0.125 ms | observed order |
|---|---|---|
| speed | 0.17 % | −0.62 |
| current | 1.37 % | −0.31 |
| same, with `delay_steps: 0` | 0.07 %, 0.59 % | 1.01, 1.06 |

- Passes at `tolerance: 0.02`, but the change **does not shrink**
- The controller samples at the macro step and sees the speed **one step late**: a finer step is a *different*,
  faster controller, not a more accurate one

Note: The convergence check reruns at half and a quarter of the step and compares. Here the change stays small, but
it does not shrink: the observed order is negative. That is not a numerical problem. The controller samples once
per macro step and sees the speed one step late, so a smaller step makes a faster controller. Without the delay the
order is one, as expected for this co-simulation scheme.

---
# Golden waveforms, corners and faults

```yaml
golden: {file: golden/fan-verified.csv, every: 0.01, signals: {motor.speed: 0.01, motor.current: 0.001}}
scenarios:
  - {name: hot-winding, parameters: {motor.r: 2.62}, expect: [{metric: current.peak, max: 6.0}]}
  - name: tacho-reads-low
    faults: [{signal: controller.measured, type: gain, gain: 0.9, start: 0.6}]
    expect: [{metric: dip.max, max: 450.0}]
```

| Scenario | Result |
|---|---|
| nominal | overshoot 0.2 %, settling 0.017 s, current peak 5.48 A |
| low-battery (10.8 V) / hot-winding (2.62 Ω) | settling 0.019 s / 0.034 s |
| tacho-reads-low (10 % from 0.6 s) | top speed 444.7 rad/s |

Note: The golden check compares eighty one samples with a file you approved, and reports the first difference.
Scenarios are the requirements at the corners: a low battery, a hot winding. A scenario can also inject a fault.
Here the tachometer reads ten percent low from point six seconds, so the fan runs to about four hundred and forty
five radians per second, still under its limit.

---
# verify, in the Lab and in CI

![The verified fan in the Lab: scope, current and input power](lab.png)

```bash
embeddyn mechatronics verify examples/lectures/12-verification/fan-verified.yaml -o verify.json   # 4 s, exit 0
embeddyn mechatronics verify … --update-golden        # approve an intended change, commit the CSV
```

Note: In the Lab the fan looks as before, with a second meter for the input power. On the command line, verify
runs all four checks in about four seconds and exits with status one if any fails, so it gates a continuous
integration job. When a change to the waveforms is intended, update the golden file and commit it with the change,
so the review shows the difference.

---
# tune: let the computer pick the gains

```yaml
project: ../fan-verified.yaml
parameters:
  ctl.kp: {initial: 0.002, min: 0.0005, max: 0.02, scale: log}
  ctl.ki: {initial: 0.05, min: 0.01, max: 2.0, scale: log}
objective: [{metric: speed.itae, weight: 1.0}, {metric: current.rms, weight: 0.01}]
constraints: [{metric: speed.overshoot, max: 2.0}, {metric: current.peak, max: 6.0}]
```

| | Start (lecture 1) | Nelder–Mead | CMA-ES |
|---|---|---|---|
| kp, ki | 0.002, 0.05 | 0.00232, 0.300 | 0.00193, 0.265 |
| objective | 0.740 | **0.0165** | 0.0187 |
| settling time | 0.202 s | 0.017 s | 0.017 s |
| runs, 4 workers | | 66 in 9.8 s | 37 in 6.1 s |

Note: A tuning spec names the parameters to vary, on a log scale for gains, an objective to minimise, and hard
constraints. Starting from lecture one's gains, Nelder Mead found gains that settle twelve times faster within the
overshoot and current limits, in sixty six runs and ten seconds. CMA-ES came close with fewer runs. Use Nelder Mead
for two or three parameters, CMA-ES for more.

---
# tolerance: how many fans meet the spec?

```yaml
parameters:
  motor.r: {nominal: 2.0, tolerance: 0.10, distribution: normal}          # ±10 % = 3σ
  motor.j: {distribution: uniform, minimum: 1.2e-6, maximum: 1.8e-6}      # two blade moulds
  motor.supply: {distribution: normal, mean: 12.0, sigma: 0.3}
monte_carlo: {samples: 200, sampling: lhs}
sensitivity: {base_samples: 64, bootstrap: 200}
```

| Yield | 95 % interval | What fails | Runs |
|---|---|---|---|
| **98.5 %** | 95.7–99.5 % | current peak > 6 A, 3 of 200 | 200 + 448 (Sobol) in 62 s |

Note: Tuning found the best gains for the nominal parts. The tolerance command asks how many real fans, each with
its own resistance, magnet, blade and supply, meet the spec. Two hundred Latin hypercube samples gave a yield of
ninety eight and a half percent. Every failure was the current peak, in three units with a low resistance and a
high supply.

---
# Sobol: which part is to blame?

| Output | Biggest total index |
|---|---|
| overshoot | blade inertia `motor.j` 0.85 |
| current peak | resistance `motor.r` 0.47, supply 0.47 |
| speed under load | load torque 0.66 |

- The yield says **how often**, the Sobol indices say **why**
- `failing_samples` lists the bad units: rerun one with `--parameter-overrides`

Note: Sobol indices split the spread of each output among the parameters. The overshoot depends almost only on the
blade's inertia. The current peak depends on the resistance and the supply, half and half. The speed under load
depends on the load. So a tighter blade tolerance would not help the current failures at all. The result also lists
the failing samples, to rerun one and look at it.

---
# Models from data, models for others

```bash
embeddyn mechatronics estimate examples/mechatronics/estimation/dc-motor.yaml -o est.json
embeddyn mechatronics fmu-export embeddyn.mechatronics.motors:DCMotor --name FanMotor -p coulomb=0 -o dist/
embeddyn mechatronics fmu-check dist/FanMotor.fmu
```

| Command | Result |
|---|---|
| `estimate`: 5 parameters from a bench step test | resistance 2.4003 Ω (95 %: 2.3984–2.4021), reduced χ² 0.96; 37 runs, 5.6 s |
| `fmu-export`, `fmu-check` | `FanMotor.fmu`, FMI 3.0 co-simulation, state save and restore, valid |

Note: Two more ways a model meets the outside world. Estimate fits physical parameters to a recorded bench test, with
a confidence interval for each: here the resistance to a tenth of a percent, with residuals as large as the noise.
And fmu-export packs a Python plant as an FMI three FMU, which other simulation tools can load. The check validates
it and runs a short co-simulation.

---
# Debugging a co-simulation

- Every `run` leaves a **run directory**: project, lock file, signals, `metrics.json`; `replay` checks it
- `--fault '{signal: …, type: gain, gain: 0.9, start: 0.6}'`: what if a sensor lies?
- `--parameter-overrides '{"motor.r": 1.79, …}'`: one failing unit from `tolerance`
- The Lab's **replay cursor** walks back through a run; the **metrics** tab shows the numbers
- Firmware: GDB or **cortex-debug** on the emulated MCU ([guide](../../guides/debug-firmware-cortex-debug.md))

Note: When a check fails, look closer. Every run leaves a directory with the project, its lock file and the
signals, and replay checks that it is consistent. A fault can be injected from the command line, and a failing
unit from the tolerance analysis can be rerun with its parameter values. In the Lab, the replay cursor walks back
through time. For firmware, attach a debugger to the emulated microcontroller.

---
# Deployment: the standalone program

| Download | Platform |
|---|---|
| `embeddyn-<version>-linux-x86_64.tar.gz`, `.AppImage` | Linux x86-64 |
| `embeddyn-<version>-windows-x64-setup.exe`, `.zip` | Windows 10/11 x64 |

- The Lab and the whole command line, with its own Python: no Python, Node.js or Electron needed
- Renode, OpenOCD, GDB, ngspice, Webots are **not** bundled: **Lab ▸ Settings ▸ Tools** or `RENODE_BIN`, …
- `python tools/deploy.py build --package` builds it (PyInstaller, one platform at a time)

Note: To give the Lab to someone without Python, use the standalone program. It brings its own Python and every
dependency of the Lab and the command line, for Linux and Windows. External tools such as Renode or ngspice are not
bundled: the program finds them from an environment variable, from the Lab's tool settings, or on the path. One
script builds it with PyInstaller.

---
# Homework

**A fan for a harsher product** — `examples/lectures/12-verification/homework/`

- A bigger blade (1.5 × the inertia), a 5.5 A driver, −20 to 100 °C
- The lecture's gains, tuned at nominal, fail the **cold-winding** and **heavy-blade** corners
- Use `tune` to find gains that pass **all five** corners; report the yield with `tolerance`

Note: Your homework is the same fan in a harsher product: a bigger blade, a smaller driver, and a wider temperature
range. The gains from this lecture were tuned at the nominal values and fail two of the five corners. Use the
tuning command to find gains that pass them all, then report the yield over the spreads. The two failing corners
pull the gains in opposite directions, so think before you tune.

---
# Summary

- **energy**, **convergence**, **golden**, **scenarios**: is the model right, and does it meet the spec?
- **tune** for the best gains, **tolerance** for the yield and the culprit, **estimate** for the parameters
- **FMU** export for other tools, the **standalone** program for other people
- You can now build, run, check, tune and ship a mechatronic co-simulation

Note: To sum up the lecture: four checks tell you whether the model is right and meets its spec. Tune finds the
best gains, tolerance tells you how many units will work and which part to blame, and estimate gets the parameters
from a bench. FMUs and the standalone program take the work to other tools and people. That ends the series.
Thank you for following it.
