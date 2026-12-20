# Tutorials

Each tutorial adds one capability, using an example that ships in `examples/mechatronics/`. Run the commands from the embeddyn root. Every figure here was produced from exactly these commands.

!!! tip "Video tutorials"
    Two narrated recordings of real Lab sessions: [from firmware to a working motor drive](../embeddyn-tutorial/index.md#the-lab-from-firmware-to-a-working-motor-drive)
    (Component builder, pin configurator, Renode, ngspice, instruments) and
    [a UART network of 124 MCUs](../embeddyn-tutorial/index.md#a-uart-network-of-124-mcus) (one firmware, line monitor, deploy to every node).

| # | Tutorial | You learn | Needs |
|---|---|---|---|
| 1 | [DC motor speed loop](dc-motor.md) | signals, couplings, delays, metrics, run outputs | nothing (`--mock`) |
| 2 | [A switching bridge in ngspice](ngspice.md) | electrical detail without touching the rest | libngspice |
| 3 | [A robot arm in MuJoCo](mujoco-arm.md) | named instances, Python plants, multibody physics | `mujoco` |
| 4 | [Firmware in the loop: RC servo](rc-servo-firmware.md) | Renode, bindings, PWM capture, ADC | Renode |
| 5 | [Arm joint with SPI and I²C sensors](arm-joint-sensors.md) | encoders, SPI device models, sensor feeds, thermal derating | Renode ≥ 1.17, `mujoco` |
| 6 | [Several instances and FMUs](instances-and-fmus.md) | two motors on one bus, FMU import | nothing |
| 7 | [Tuning controller gains](tuning.md) | objectives, constraints, Nelder–Mead vs CMA-ES, parallel runs | nothing (Renode for the firmware part) |
| 8 | [Tolerances and yield](tolerance.md) | Monte Carlo, Sobol indices | nothing |
| 9 | [Estimating parameters](estimation.md) | replaying a bench test, confidence intervals | nothing |
| 10 | [Verifying a model](verification.md) | energy balance, convergence, golden files, scenarios | nothing |
| 11 | [Building and running in the Lab](lab.md) | the GUI: parts, wires, instruments, 3-D | nothing |
| 12 | [Adding a new MCU to the Lab](add_new_mcu.md) | Renode platforms, dev-board parts, demo firmware | arm-none-eabi-gcc (Renode to run) |
| 13 | [From pinout to debugger: LP-MSPM0C1104](mspm0c1104-pinout-debug.md) | pin configurator, DriverLib project, emulation setup, cortex-debug in Renode, the firmware in the Lab | MSPM0 SDK, Arm GCC + gdb, Renode, VS Code |

```mermaid
flowchart LR
  T1[1 DC motor] --> T2[2 ngspice]
  T1 --> T3[3 MuJoCo arm]
  T1 --> T4[4 RC servo FIL]
  T3 & T4 --> T5[5 Arm + sensors]
  T1 --> T6[6 Instances & FMUs]
  T1 --> T7[7 Tuning] --> T8[8 Tolerance]
  T1 --> T9[9 Estimation]
  T1 --> T10[10 Verification]
  T1 --> T11[11 Lab]
  T4 --> T12[12 New MCU]
```

Tutorials 1–3 and 6–11 run on any machine with the Python package. 12 needs an Arm GCC (and Renode to run what it builds); 13 the MSPM0 SDK, Arm GCC with gdb, Renode and VS Code. 4 and 5 need Renode (see [installation](../getting-started/installation.md#external-simulators)); 5 also needs the 1.17 protocol for SPI.
