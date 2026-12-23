# Reference

Complete, dry descriptions of every file format, option and command. To learn, use the
[tutorials](../tutorials/index.md); for the reasons, [How it works](../theory/index.md).

## Files and commands

| Page | Covers |
|---|---|
| [Project file](project-file.md) | every top-level key of a project YAML |
| [Command line](cli.md) | all `embeddyn mechatronics` commands and options (generated, with hand-written sections for `import`, `board`, `library`, `cluster`, `sensor`, `target` and `stm32`) |
| [The Lab](lab.md) | screen layout, every workspace, instruments, file format, HTTP API. For an introduction to one tab see [The Lab, tab by tab](../lab/index.md) |
| [Examples catalogue](examples.md) | every example project and specification |

## Simulator adapters

| Page | Covers |
|---|---|
| [Renode adapter](renode.md) | protocols, binding kinds, ADC, PWM, encoder, UART, CAN, SPI, I²C, build notes |
| [ngspice adapter](ngspice.md) | shared-library stepping, netlist rules, bindings |
| [MuJoCo adapter](mujoco.md) | model addresses, drive modelling, determinism |
| [Instances and FMI](instances-and-fmi.md) | named instances, FMU import and export, Reference-FMU checks |
| [Multi-board buses, radios and analyzer](multiboard-comms.md) | CAN, CANopen, BLE, Wi-Fi, NFC, RFID and LoRaWAN between boards; the analyzer; the medium model |
| [Light-curtain bench and Webots](light-curtain-bench.md) | the optical bench example and the Webots adapter |

## Analysis

| Page | Covers |
|---|---|
| [Metrics and tuning](tuning.md) | metric types, tuning specification, methods, measured results |
| [Tolerance analysis](tolerance.md) | tolerance specification, distributions, Monte Carlo, Sobol |
| [Parameter estimation](estimation.md) | estimation specification, method, validation |
| [Verification](verification.md) | energy, convergence, golden, scenarios |
| [Fault injection](faults.md) | faults on signals and on UART and CAN traffic |

## Parts and chips

| Page | Covers |
|---|---|
| [Sensor chips](sensor-chips.md) | the sensor drivers and their models, the bench that checks one against the other, adding one |
| [The 1000 most popular parts](popular-parts.md) | microcontrollers, sensors, displays and actuators by popularity, and which embeddyn emulates (generated) |
| [Popular parts: what was added](parts-added.md) | how the list is made, what each batch added, how each part is proven |
| [Example: STM32L476 RC servo](rc-servo-l476.md) | the firmware, platform and servo model in detail |

## Elsewhere

| Page | Covers |
|---|---|
| [Tools](../tools/index.md) | the integrated tools and their own manuals |
| [Studio CLI reference](../user/CLI_REFERENCE.md) | `embeddyn studio`, `embeddyn rf`, `embeddyn library`, `embeddyn services` and the bootstrap |
| [Glossary](../getting-started/glossary.md) | every term in one or two sentences |
