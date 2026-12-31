# Glossary

The words embeddyn uses, each in one or two sentences, with the page that explains it.

## The model

Project
:   One YAML file that describes a whole system: its signals, instances, couplings, parameters and metrics. The command
    line and the Lab both work on it. [Project file](../reference/project-file.md)

Signal
:   A named value on the shared bus, such as `motor.current`, with a domain, a unit and an initial value.
    [Core concepts](concepts.md#signals)

Domain
:   The kind of physics a signal or instance belongs to: firmware, electrical, mechanical, thermal or environment.
    The domain decides the order in which instances run inside a step.

Instance
:   One running simulator or model: a Renode machine, an ngspice circuit, a MuJoCo model, a Python plant, an FMU.
    [Core concepts](concepts.md#instances-and-adapters)

Adapter (backend)
:   The code between embeddyn and one kind of simulator. `backend: renode` selects the Renode adapter.
    [How it works](../theory/index.md)

Coupling
:   A rule that copies one signal into another every step, through an optional gain, offset, delay or transform.
    [Core concepts](concepts.md#couplings)

Parameter
:   A named number with a unit and its origin, used by plants, firmware bindings and the analysis tools. Tuning and
    tolerance analysis work by changing parameters. [Core concepts](concepts.md#parameters)

Plant
:   The model of the thing that is controlled: a motor, an arm, a heater. A Python plant is a small class with inputs,
    outputs and a step function. [Write a Python plant](../guides/python-plant.md)

Binding
:   The link between a signal and something in a simulator: a pin, an ADC channel, a RAM variable, a SPICE source.
    [Bind firmware variables](../guides/firmware-bindings.md)

## Running

Macro step
:   The fixed time step at which all instances exchange signals (`step_seconds`). An instance may take smaller steps
    inside it. [Master algorithm](../theory/master-algorithm.md)

Co-simulation
:   Several simulators running one system together, each solving its own part and exchanging values at fixed times.

Master
:   The part of embeddyn that owns the time and tells each instance when to step. It is deterministic: the same
    project gives the same rows.

Mock
:   A built-in stand-in for a simulator. `--mock` runs any project without Renode, ngspice or MuJoCo.

Firmware in the loop (FIL)
:   The real, unmodified firmware file runs on an emulated microcontroller against modelled hardware.
    [Tutorial 4](../tutorials/rc-servo-firmware.md)

Hardware in the loop (HIL)
:   A real board is connected to simulated surroundings, or measured beside the simulation.
    [Distributed runs, HIL and digital twin](../user/MECHATRONICS.md)

Run
:   One execution of a project. It leaves rows (one per macro step), telemetry, events and a manifest that says
    exactly what ran. [Your first simulation](first-simulation.md#4-what-was-written)

Manifest
:   The record of a run: the hash of the project, the resolved parameters, the versions of the adapters.

Session
:   A simulator started by the Lab's Emulation tab by itself, outside a co-simulation: a Renode machine, an OpenOCD
    connection or a program of this computer. [Emulation tab](../lab/emulation.md)

## Analysing

Metric
:   A number computed from a run: rise time, overshoot, energy, RMS. [Metrics](../theory/metrics.md)

Tuning
:   An optimiser changes parameters until an objective built from metrics is as small as possible.
    [Tutorial 7](../tutorials/tuning.md)

Tolerance analysis, yield
:   Many runs with parts varied inside their tolerances. The yield is the share of runs that meet the specification.
    [Tutorial 8](../tutorials/tolerance.md)

Sobol index
:   A number between 0 and 1 that says how much of the spread of a result one parameter causes.
    [Uncertainty and sensitivity](../theory/uncertainty.md)

Estimation
:   Fitting model parameters to a measured recording. [Tutorial 9](../tutorials/estimation.md)

Verification
:   Checks that keep a model trustworthy: energy balance, step-size convergence, golden waveforms, scenarios.
    [Tutorial 10](../tutorials/verification.md)

Golden waveform
:   An approved recording of a run. A later run that differs from it fails the check.

Scenario
:   A named variation of a project with limits on its metrics; a test case. Homework is graded with scenarios.

Fault injection
:   A signal or bus frame is disturbed on purpose (stuck, noisy, lost, corrupted) to see how the firmware reacts.
    [Fault injection](../reference/faults.md)

Digital twin
:   A model kept in step with a real unit through measurements, used to compare, calibrate and predict.

## The tools and their files

The Lab
:   embeddyn's browser workbench with twenty-eight tabs. [The Lab, tab by tab](../lab/index.md)

Workspace
:   One tab of the Lab.

Studio
:   The services behind several Lab tabs (assets, firmware analysis, sessions, telemetry). They once had a web page of
    their own; the Lab now shows them. [Platform](../user/README.md)

Service, tool
:   A program of its own that embeddyn integrates as a Git submodule under `externals/`, such as the pin configurator
    or SolidCraft. [Tools](../tools/index.md)

Renode
:   The emulator that runs the firmware: it models the processor and its peripherals instruction by instruction.
    `.repl` files describe a platform, `.resc` files are scripts. [Renode adapter](../reference/renode.md)

ngspice
:   The circuit simulator. A netlist (`.cir`) describes the circuit. [ngspice adapter](../reference/ngspice.md)

MuJoCo
:   The multibody physics engine: joints, gravity, contacts. Models are MJCF (`.xml`) files.
    [MuJoCo adapter](../reference/mujoco.md)

FMU, FMI
:   FMI is a standard for exchanging simulation models; an FMU is one such model in a file.
    [Instances and FMI](../reference/instances-and-fmi.md)

ELF
:   The firmware file a compiler produces, with code, data and (with `-g`) the names of variables.

Touchstone file
:   A text file (`.s1p`, `.s2p`) with the S-parameters of an RF network, as a network analyser writes it.
    [Tutorial 14](../tutorials/rf-filter.md)

Dev board, part
:   A board or component that can be placed on the Lab's schematic, with its pins, pictures and behaviour.
    [Dev boards in the Lab](../guides/dev-boards.md)
