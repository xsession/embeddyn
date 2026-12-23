# Start here

This section takes you from nothing to a running co-simulation in about ten minutes, and then gives you the few ideas
and words that every other page uses.

## Do these in order

| Step | Page | Time | You end up with |
|---|---|---|---|
| 1 | [Installation](installation.md) | 5 min | the `embeddyn` command (or use the [standalone program](standalone.md): no Python setup) |
| 2 | [Your first simulation](first-simulation.md) | 10 min | a DC motor speed loop that ran, a CSV and a plot |
| 3 | [Core concepts](concepts.md) | 10 min | signals, instances, couplings, the macro step, parameters |
| 4 | [Choose your learning path](learning-paths.md) | 2 min | the tutorials, guides and lectures that fit your job |

Keep the [glossary](glossary.md) open in a tab: it explains each word in one or two sentences.

!!! tip "No simulators installed? Use `--mock`."
    Every example runs with `--mock`, which swaps firmware, electrical and mechanical backends for built-in
    deterministic models. That is enough for stage 1 of the tutorials and for checking a project file before the real
    tools are set up.

## What embeddyn is, in one picture

![One project file, every domain in step, one run to analyse](../diagrams/overview.drawio.svg)

You describe the product once, in a project file. embeddyn runs each part in the simulator that suits it (your real
firmware in Renode, the circuit in ngspice, the mechanism in MuJoCo) and keeps them in step. Every run can then be
measured, tuned, checked against tolerances and compared with the real board.

## Two ways to work

| | Command line | The Lab |
|---|---|---|
| Start | `embeddyn mechatronics run project.yaml` | `./run.sh` or `embeddyn lab project.yaml --open` |
| Good for | scripts, CI, sweeps of thousands of runs | drawing, wiring, instruments, looking at what happens |
| Files | the same project YAML | the same project YAML |
| Read next | [command line reference](../reference/cli.md) | [the Lab, tab by tab](../lab/index.md) |

They are two views of the same project: draw it in the Lab, run it in CI.

## If something does not work

[Troubleshooting](../user/TROUBLESHOOTING.md) lists the common failures. `embeddyn mechatronics doctor` prints which
simulators embeddyn found.
