# Choose your learning path

embeddyn covers much ground, and nobody needs all of it on the first day. Find the row that matches your job, follow
its steps in order, and leave the rest for the day you need it.

![The learning path: four stages](../diagrams/learning-path.drawio.svg)

Everybody starts with [Your first simulation](first-simulation.md) and [Core concepts](concepts.md). After that:

## By what you do

=== "Firmware"

    You write the C code and want to run it before the board exists.

    | Step | Do this | You can then |
    |---|---|---|
    | 1 | [Tutorial 4 · Firmware in the loop](../tutorials/rc-servo-firmware.md) | run your ELF in Renode against a modelled servo |
    | 2 | [Bind firmware variables](../guides/firmware-bindings.md) | read and write RAM by name |
    | 3 | [Debug with cortex-debug](../guides/debug-firmware-cortex-debug.md) | set breakpoints in the emulation |
    | 4 | [Tutorial 5 · SPI and I²C sensors](../tutorials/arm-joint-sensors.md) | let the firmware talk to modelled chips |
    | 5 | [Fault injection](../reference/faults.md) | prove that the firmware reacts to a broken sensor |
    | Lab tabs | [Emulation](../lab/emulation.md), [Monitor](../lab/monitor.md), [Logs](../lab/logs.md), [States](../lab/states.md) | |

    Needs: Renode, an Arm GCC.

=== "Control and mechatronics"

    You design the loop and want numbers: overshoot, margin, yield.

    | Step | Do this | You can then |
    |---|---|---|
    | 1 | [Tutorial 1 · DC motor speed loop](../tutorials/dc-motor.md) | read and change a three-domain project |
    | 2 | [Write a Python plant](../guides/python-plant.md) | model your own mechanism |
    | 3 | [Tutorial 7 · Tuning](../tutorials/tuning.md) | let the optimiser find the gains |
    | 4 | [Tutorial 8 · Tolerances and yield](../tutorials/tolerance.md) | know how many units will meet the specification |
    | 5 | [Tutorial 9 · Estimation](../tutorials/estimation.md) | fit the model to a bench recording |
    | 6 | [Tutorial 10 · Verification](../tutorials/verification.md) | keep the model honest in CI |
    | Lab tabs | [Design](../lab/design.md), [Control](../lab/control.md) | |

    Needs: nothing but the Python package.

=== "Electronics"

    You draw the circuit and the board.

    | Step | Do this | You can then |
    |---|---|---|
    | 1 | [Build a circuit on a breadboard](../guides/breadboard.md) | run a circuit in 3-D with a meter and a scope |
    | 2 | [Analyse a circuit](../guides/circuit-analysis.md) | do transient, AC, DC and noise runs |
    | 3 | [Tutorial 2 · A switching bridge in ngspice](../tutorials/ngspice.md) | put a real circuit into the control loop |
    | 4 | [Your own board in the Lab](../guides/your-own-board.md) | run firmware on your board, LEDs and displays live |
    | 5 | [Check a design against rules](../guides/design-rules.md) | catch wrong connections before the layout |
    | 6 | [Tutorial 14 · An RF filter](../tutorials/rf-filter.md) | design, tune and export an RF circuit |
    | Lab tabs | [Design](../lab/design.md), [Catalog](../lab/catalog.md), [Pins](../lab/pins.md), [RF / EMC](../lab/rf.md), [Harness](../lab/harness.md) | |

    Needs: libngspice; KiCad for the import guides.

=== "FPGA"

    | Step | Do this | You can then |
    |---|---|---|
    | 1 | [The HDL tab](../lab/hdl.md) | open a design and simulate it |
    | 2 | [An FPGA beside an MCU on SPI](../guides/fpga-mcu-spi.md) | run your HDL next to real MCU firmware |
    | 3 | [A processor inside the FPGA](../guides/soft-mcu-in-fpga.md) | run C firmware on a soft RISC-V |
    | 4 | [The FPGA loader tab](../lab/loader.md) | load the real device |
    | Lecture | [11 · FPGA and HDL co-emulation](../lectures/11-fpga/index.md) | |

    Needs: Node.js, Verilator and Yosys (the OSS CAD Suite), Renode.

=== "Mechanics"

    | Step | Do this | You can then |
    |---|---|---|
    | 1 | [Tutorial 3 · A robot arm in MuJoCo](../tutorials/mujoco-arm.md) | simulate joints, gravity and contacts |
    | 2 | [Mechanical design and physical simulation](../guides/mechanical-multiphysics.md) | draw the part and run flow and heat studies |
    | 3 | [The Mechanical tab](../lab/mechanical.md) | pass the design to the co-simulation |
    | Lecture | [9 · Mechanics: MuJoCo and SolidCraft](../lectures/09-mechanics/index.md) | |

    Needs: the `mujoco` package; SolidCraft for step 2.

=== "Test and validation"

    | Step | Do this | You can then |
    |---|---|---|
    | 1 | [Tutorial 10 · Verification](../tutorials/verification.md) | write scenarios with limits |
    | 2 | [Fault injection](../reference/faults.md) | break signals and bus frames on purpose |
    | 3 | [Run many simulations in parallel](../guides/parallel-runs.md) | run the whole matrix in minutes |
    | 4 | [The Bench tab](../lab/bench.md) | measure the real board with the same limits |
    | 5 | [Distributed runs, HIL and digital twin](../user/MECHATRONICS.md) | compare the model with the product in the field |

=== "I have an existing product"

    | Step | Do this | You can then |
    |---|---|---|
    | 1 | [Import a board project](../guides/import-a-board.md) | turn KiCad + CubeMX into an emulated board |
    | 2 | [Read a board from its manufacturing files](../guides/pcb-files.md) or [from photos](../guides/pcb-photo.md) | rebuild a board you have no sources of |
    | 3 | [The Firmware RE tab](../lab/firmware.md) | understand an image without source |
    | 4 | [Emulate a real product end to end](../guides/emulate-a-product.md) | follow a complete worked example |

## By how you like to learn

| You prefer | Go to |
|---|---|
| doing, one small step at a time | the [tutorials](../tutorials/index.md): each adds one capability and ends with exercises |
| watching first | the [video tutorials](../embeddyn-tutorial/index.md): eight recorded sessions with chapters and subtitles |
| a course with theory and homework | the [lecture series](../lectures/index.md): slides, a video, an example and a graded homework per lecture |
| understanding before using | [How it works](../theory/index.md) |
| looking things up | the [reference](../reference/index.md) and the [glossary](glossary.md) |

## How the documentation is built

The pages follow one rule: each kind of page has one job.

| Kind | Its job | It answers |
|---|---|---|
| Tutorial | teach, step by step, with a result you can check | "show me" |
| The Lab, tab by tab | orient you on one screen | "what is this tab for?" |
| How-to guide | solve one task for somebody who knows the basics | "how do I…?" |
| How it works | explain, with the reasons and the equations | "why?" |
| Reference | describe everything, completely and dryly | "what exactly?" |
| Tools | the manual of each integrated tool, from its own repository | "how does this tool work?" |
