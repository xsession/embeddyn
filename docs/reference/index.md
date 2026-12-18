# Reference

Complete descriptions of every file format, option and command. For explanations see [Theory of operation](../theory/index.md); for walkthroughs, the [Tutorials](../tutorials/index.md).

| Page | Covers |
|---|---|
| [Project file](project-file.md) | every top-level key of a project YAML |
| [Command line](cli.md) | all `embeddyn mechatronics` commands and options (generated, with hand-written sections for `import`, `board`, `library`, `cluster`, `sensor`, `target` and `stm32`) |
| [Renode adapter](renode.md) | protocols, binding kinds, ADC/PWM/encoder/UART/CAN/SPI/I²C, build notes, validation history |
| [ngspice adapter](ngspice.md) | shared-library stepping, netlist rules, bindings |
| [MuJoCo adapter](mujoco.md) | model addresses, drive modelling, determinism |
| [Instances and FMI](instances-and-fmi.md) | named instances, FMU import/export, Reference-FMU checks |
| [Metrics and tuning](tuning.md) | metric types, tuning spec, methods, Python plants, measured results |
| [Tolerance analysis](tolerance.md) | tolerance spec, distributions, Monte Carlo, Sobol |
| [Parameter estimation](estimation.md) | estimation spec, method, validation |
| [Verification](verification.md) | energy, convergence, golden, scenarios |
| [The Lab](lab.md) | screen layout, editing, instruments, file format, API |
| [Integrated tools](../tools/index.md) | the submodule tools behind the Pins, HDL, Harness, Mechanical, UI and Emulation workspaces |
| [Sensor chips](sensor-chips.md) | the 190 sensor drivers and their models, the bench, adding one, CHSM's device modules |
| [The 1000 most popular parts](popular-parts.md) | microcontrollers, sensors, displays and actuators by popularity, and which embeddyn emulates (generated) |
| [Popular parts: what was added](parts-added.md) | how the list is made and refreshed, the parts and chips the three batches added, how each is proven, wiring conventions |
| [Example: STM32L476 RC servo](rc-servo-l476.md) | the firmware, platform and servo model in detail |
| [Examples catalogue](examples.md) | every example project and spec |
