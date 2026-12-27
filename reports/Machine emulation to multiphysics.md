# Connect emulated machines to SolidCraft through load files

**Do not run the emulator and the field solver step by step together. Record a run, turn it into a "load case" file, solve the fields offline, and send a small fitted model or table back into the emulation.** This is the recommended design because the time scales are too far apart: at 1000 times slower than real time, 10 minutes of machine time needs about 7 days of solving. SolidCraft can already do airflow with steady heat, natural convection, vibration modes, antennas and X-ray anode heat. It has no solver for motor magnetics or for static stress on CAD parts, so those need Elmer and CalculiX as separate programs. Three things block good results today: the installed SolidCraft solver has no GPU support built in, its heat model leaves out radiation and turbulence, and the emulated printer heats 8 and 25 times too fast on purpose. The best first link is the CT tube, because its scan data already has the form the solver wants. The best first link with real firmware is the printer hotend. Expect a few percent error on heat stored in metal, but 20 to 30 % on local air cooling until you measure something.

*State: 25 December 2026. I checked the claims marked **[checked]** in the local source or on this computer. I started no simulation, solver run or build. Everything else comes from the research notes and their sources. "Own estimate" means arithmetic or judgement, not a measurement.*

**Words used here**

| Term | Meaning |
|---|---|
| CFD | Computing how air or liquid flows |
| Conjugate heat | Heat in the solid parts and in the air, solved together |
| LBM | Lattice Boltzmann method: a CFD method that suits graphics cards |
| FEM | Finite element method: splits a part into small elements; used for stress and magnetics |
| FDTD | A time-stepping method for radio waves |
| Back-EMF | The voltage that a turning motor produces against its supply |
| Reduced model | A few equations or a table that copy a slow solver's answer quickly |
| RMS | Root mean square: the steady value with the same heating effect |
| h | Heat transfer coefficient, W/(m²·K): how well air cools a surface |

## Recorded loads go out, small models come back

```text
 emulation run ──► load case ──► study ──► solver ──► fields (for people)
 (firmware +       (energy,      (CAD +    (SolidCraft,      │
  motion)           forces,       materials) OpenFOAM,       ▼
     ▲              poses)                   CalculiX,   reduced model
     │                                       Elmer)      or table
     └──────────────── runs live beside the firmware ◄───────┘
```

Four coupling methods exist. Choose by asking whether the field changes what the firmware does.

| Situation | Method | Example |
|---|---|---|
| The firmware never notices the field | One way: load file to solver | Link stress, frame vibration, emission check |
| The field reacts at once and depends on few values | Table | Motor torque and back-EMF; h against fan speed |
| The field has memory and feeds a sensor | Reduced model | Hotend, motor winding, X-ray tube |
| Strong effect both ways, in milliseconds | Live coupling, short window only | Rare; decide after the tables work |

The parts of this design have published support, but I found no study that joins them all with real firmware. In one example, a heat-sink model with about 30,000 states took over 30 hours, and a 5-state reduced model ran the same case in under 5 seconds ([MathWorks](https://www.mathworks.com/help/control/ug/create-lpv-model-and-compare-with-full-model.html)). For a motor, tables ran about 50 times faster than direct FEM coupling, with a phase-current error of 0.019 A at 125 A peak ([motor model comparison](https://zenodo.org/records/7067220/files/06_ComparativestudybetweenPMSMmodelsusedforNVHsystem-levelsimulation-NCR-2-6.pdf)).

The Lab also limits live coupling. A step call blocks, and a part of the system cannot step more slowly than the main step ([scheduler](../embeddyn/mechatronics/runtime/scheduler.py)).

### What flows where, and in which format

| Data | From → to | Format |
|---|---|---|
| Raw run | Lab → load case tool | Existing `.json` + `.npz` (Lab) or Parquet (command line) ([runs](../embeddyn/mechatronics/gui/runs.py), [telemetry](../embeddyn/mechatronics/storage/telemetry.py)) |
| Load case | Tool → study | **New:** small JSON for the mapping, Parquet for the time table |
| Geometry | SolidCraft → outside solver | [Exchange snapshot](../externals/solidcraft/docs/formats/exchange-snapshot.md) (keeps face names), STEP, or [STL with one solid per face](../externals/solidcraft/docs/formats/stl-face-solids.md) |
| Study | Load case → SolidCraft | Commands over the existing session, or `case.json` for `cfd-solve` |
| Fields | Solver → viewer | VTU/PVD, which SolidCraft already writes; VTKHDF for long moving results |
| Slow feedback | Fit tool → Lab | JSON values for a Lab thermal part, or a Python plant exported as an FMU ([exporter](../embeddyn/mechatronics/fmi_export.py)) |
| Motor feedback | Elmer sweep → Lab | `.npz` table of flux linkage and torque against current and angle |

A load case could look like this (proposed, does not exist yet):

```json
{"schema": "embeddyn/loadcase/1",
 "run": "<run id>", "design": "voron.sc", "window_s": [0, 600],
 "map": [
  {"signal": "wiring.hotend_heat", "statistic": "energy", "unit": "J",
   "target": {"body": "heater_block"}, "quantity": "power_w"},
  {"signal": "controller.part_fan", "statistic": "mean", "unit": "1",
   "target": {"fan": "part_fan"}, "quantity": "speed_fraction"}],
 "table": "loads.parquet", "hash": "<geometry + materials + loads + solver settings>"}
```

Three rules protect accuracy:

- **Store energy in joules per window, not only average power.** Then changing the window length cannot lose heat.
- **Average i², not i.** Copper loss is R·mean(i²).
- **Use the motion that the firmware really made, not the G-code.** G-code leaves out acceleration planning and faults. This is the main thing that your emulation adds over published printer studies.

The hash lets the tool skip a study that it has already solved. The antenna link in [rffield.py](../embeddyn/mechatronics/gui/rffield.py) already does the whole circle (build, run, poll, read back), so copy that pattern.

## SolidCraft covers half the physics, with hidden limits

### What I checked in the source

| Claim | Result |
|---|---|
| GPU solver | **[checked]** The code exists behind a build option, `gpu`, which is off by default ([Cargo.toml](../externals/solidcraft/companion/cfd-solvers-rs/Cargo.toml)). The start script builds without it ([script](../externals/solidcraft/scripts/run-multiphysics.sh)). The present program lists no cards, although the V100 is visible to its driver. |
| 32,768-cell limit | **[checked]** This is the limit of the *application*, together with 20,000 steps and 50 million cell-steps ([lib.rs, line 75](../externals/solidcraft/crates/multiphysics/src/lib.rs#L75)). At the full grid, that allows only about 1,500 steps. |
| Transient heat | **[checked]** Heat follows time only if `buoyancy` is set. Otherwise the solver makes one steady solution from the flow ([poly.rs, line 947](../externals/solidcraft/companion/cfd-solvers-rs/src/case/poly.rs#L947)). The GPU path works the same way. |
| Heat model | **[checked]** The solver's own report lists "laminar" and "no_radiation" as assumptions ([conjugate.rs, line 1197](../externals/solidcraft/companion/cfd-solvers-rs/src/case/conjugate.rs#L1197)). |
| Heat with GPU flow | **[checked]** The GPU refines only the flow. Heat stays on the coarser case grid ([lattice.rs, header](../externals/solidcraft/companion/cfd-solvers-rs/src/case/lattice.rs#L1)). |
| `xray_anode_heat` | **[checked]** It takes a list of exposures: name, kV, mA, seconds, pause. The limits are 32 exposures and 2,000 phases ([anode_heat.rs](../externals/solidcraft/companion/cfd-solvers-rs/src/case/anode_heat.rs)). |
| Printer heat speed-up | **[checked]** Hotend capacity is 14 J/K divided by 8; bed capacity is 190 J/K divided by 25 ([machinetools.py, line 147](../embeddyn/mechatronics/gui/machinetools.py#L147)). Both factors are settings, so they can be 1. |

The heat grid matters most. Inside the application, 32,768 cells are a 32 × 32 × 32 grid. For a 0.25 m printer chamber, one heat cell is then about 8 mm wide, even when the GPU flow is much finer. Direct use of `cfd-solve` allows about 2.1 million cells with solids **[checked]**, or about 2 mm. **For precise work, export the case and call `cfd-solve` directly.** The application also refuses results above 16 MiB.

The guide `docs/guides/mechanical-multiphysics.md` is out of date. It says that no solver for vibration modes exists, but `structural_modal3d` does. It gives 32,768 cells as the flow limit and does not mention the GPU option or the larger limit of direct runs. (One processor thread is still true for the program built here, because the `parallel` option is off too.)

### What works and what is missing

| Physics | Works in SolidCraft today | Missing in SolidCraft | Missing in the emulation data |
|---|---|---|---|
| Airflow, heat | Fans, porous coolers, steady heat, natural convection | Time tables for power and fans; transient forced cooling; radiation; turbulent heat; restart | Fan duty, fan curves, materials, loss per motor |
| Structure | Vibration modes and frequency response; joint loads from [`motion.simulate`](../externals/solidcraft/docs/motion-load-case.md) | Static stress, thermal stress, fatigue on CAD parts | Reaction forces, accelerations, materials, content above 100 to 500 Hz |
| Motors, back-EMF | Nothing for CAD parts | Magnetics with saturation, moving rotor, eddy currents | Phase currents, switching edges, winding and magnet geometry |
| Radio emission | Antenna solver (processor only, up to 4 million cells) | A link from cable currents to the study | Real edges and current for each cable |
| X-ray tube | Anode heat; steady beam steering | Eddy delay in steering; space charge | Spot size, anode layers and rotor speed as settings |

Not every machine runs firmware. **[checked]** The printer (Klipper), the laser (grblHAL), the seeing cat and two of the three arm joints use emulated chips. In the cat, firmware only steers; the gait is a formula. The CT scanner and the humanoid use formulas and models only. Their loads are still useful, but they do not yet show what firmware does.

## Four programs cover the physics on a V100

| Physics | First choice | Licence | V100 fit |
|---|---|---|---|
| Fast airflow, fans, turning parts | SolidCraft GPU LBM | MIT | Good; needs the `gpu` build; uses Vulkan, not CUDA |
| Precise heat, radiation, jets | OpenFOAM | GPL, separate program | Mostly processor. **[checked]** Version 1912 is already installed here, with `chtMultiRegionFoam` and `rhoCentralFoam`. It is old. |
| Stress, warping, modes | CalculiX | GPL, separate program | Processor is enough for frames and links; optional CUDA solver |
| Motors, back-EMF, insulation fields | Elmer | LGPL core, most physics modules GPL | Processor first; the AmgX GPU path is unproven for rotating motors |
| Cable and board emission | SolidCraft antenna solver; openEMS as a check | MIT; GPL-3.0 | Both use the processor; gprMax (GPL-3.0) can use the GPU |
| Heat of a growing print | adamantine, or a small own solver | Apache-2.0 with LLVM exceptions | Partial GPU; made for metal, so check it for plastic |
| Laser kerf in plywood | Own calibrated model | – | No validated open model was found |

Sources: [Elmer licence policy](https://raw.githubusercontent.com/ElmerCSC/elmerfem/devel/license_texts/ElmerLicensePolicy.md), [CalculiX](https://www.dhondt.de/), [openEMS](https://github.com/thliebig/openEMS), [gprMax](https://github.com/gprMax/gprMax), [adamantine](https://github.com/adamantine-sim/adamantine).

**Keep the GPL programs separate.** Write files, start the program, read files back. This is the usual way to keep their licence away from your own code, but it is not legal advice. Do not put a wrapper around them behind `SOLIDCRAFT_CFD_SOLVE`: SolidCraft checks who made a result, so the wrapper would have to claim the wrong solver name.

**Do not build on FluidX3D.** It is the fastest LBM code found, but its licence forbids commercial and military use ([licence](https://github.com/ProjectPhysX/FluidX3D/blob/master/LICENSE.md)).

**Stay on CUDA 12 and driver 580.** CUDA 13 removed support for Volta, the V100's chip family ([NVIDIA](https://docs.nvidia.com/cuda/archive/13.4.2/cuda-features-archive/index.html)). **[checked]** This computer has driver 580.196.07.

**Do not use FDTD for motors.** Its time step is limited by the speed of light across one cell. With 0.1 mm cells, one 50 Hz cycle needs about 10¹¹ steps (own estimate). Motors need a low-frequency magnetic solver, such as Elmer. FDTD is right for cable radiation in the MHz range.

For back-EMF, solve many still positions offline and store flux linkage ψ and torque T against current and angle. At run time the plant integrates `dψ/dt = v − R·i`. The back-EMF is then part of dψ/dt, so saturation and angle ripple are included. The arm's motor model already has a simple back-EMF, Ke times speed ([plants.py](../embeddyn/mechatronics/plants.py)). The table replaces the constants Ke, Kt and L.

## Each machine needs a different first study

| Machine | Signals today | Geometry | First study → what returns | Add first |
|---|---|---|---|---|
| **3-D printer** (Voron V0.2) | Heater pins, temperatures, axis position and speed; step 2 ms | Real STEP, 179 MB | Hotend cooling, steady sweep → R(fan) and C | Real heat capacity; fan and heater duty; materials |
| **Laser cutter** (OLSK) | Light power, head position and speed, lid; step 2 ms | Real STEP, 65 MB | Gantry vibration → resonances; then fume flow | Belt force, acceleration, fan signal |
| **CT scanner** | `tube_power`, `beam`, ring speed; 120 kV, 250 mA | Simple shapes in the Lab; a gantry CAD case in SolidCraft | Anode heat → corrected heat model | Spot size, anode layers, rotor speed |
| **Robot arm** | Current, power, torque, temperature per joint; step 1 ms | Simple shapes | Motor heat and table → R, C, ψ and T | Motor CAD and winding data |
| **Robot cat** | Joint load, foot force, battery total; step 5 ms | Simple shapes | Servo heat → servo temperature | Use the existing [`RCServo`](../embeddyn/mechatronics/plants.py) model with current |
| **Humanoid** | Joint load, foot force, total loss; step 1 ms | Simple shapes | Link stress → safety margin only | Reaction forces, loss per motor, CAD |

**Printer.** The two fan outputs exist but nothing uses them, and the heater is read as on or off once per step. The emulator already has a `pwm_duty` signal kind that measures the real on-time ([emulations.py](../embeddyn/mechatronics/boardkit/emulations.py)). Stepper back-EMF and emission must wait: step pulses are only counted, and the TMC2209 driver chip is not emulated.

**Laser.** The Lab model compares energy per millimetre with a limit; heat does not spread. The air-assist jet can pass 400 m/s ([nozzle study](https://www.mdpi.com/2227-9717/14/20/3326)), so SolidCraft's incompressible flow is the wrong tool for it. Use `rhoCentralFoam`. Plan test cuts, because no measured absorption value for plywood at this wavelength was found.

**CT.** One scan is 120 kV × 250 mA = 30 kW for 6 s, or 180 kJ. That maps to one exposure line. Example case 01 already has a gantry with fans and a turning ring at 120 rpm, but its README says that nothing is validated against a real scanner ([README](../externals/solidcraft/companion/cfd-solvers-rs/examples/ct-scanner/README.md)).

**CAD.** Use the STEP files, not the Lab's thinned link meshes. The solver accepts only closed surfaces, and only 2 of 53 laser pieces and 3 of 66 printer pieces in the thinned meshes are closed. Whether the STEP files carry useful part names was not checked. No Lab machine has materials, so a material table is needed in every case.

## Precision depends on inputs more than on cells

Own targets are judgements, not promises. "Limit" is what will probably dominate the error.

| Quantity | Realistic error | Limit | Validation test |
|---|---|---|---|
| Heat stored in metal | A few % (own target) | Mass and material data | Heated block with an exact solution; then one thermocouple |
| Part or hotend temperature | 5 to 10 % (own target) | h, contact, radiation | Warm-up and cooling curve at 0, 50 and 100 % fan |
| Local h under a jet | 20 to 30 % (own target) | Turbulence model | Published fit: about 25 W/(m²·K) with fan off, 200 at full fan ([source](https://arxiv.org/pdf/2109.04506)) |
| Natural convection | 1.6 % on a heated cavity (**quoted**, project's own test of version 0.18.0, processor) | Radiation, room air | De Vahl Davis heated cavity |
| Back-EMF, flux | 2 to 5 % (own target) | Magnet data | Spin the motor, record open-circuit voltage |
| Stepper holding torque | 5 to 20 % without calibration (own target) | Air gap | TEAM 13 and 20 benchmarks, then a torque arm |
| Stress and modes | A few % on simple parts (own target) | Joint stiffness, damping | Cantilever; then a tap test with an accelerometer |
| Radiated emission | No figure found | Ground path, cable layout | Use only to compare two designs |

Three facts explain the table:

- **Turbulence models limit cooling jets.** The common SST model typically gives 20 to 40 % error in heat transfer for such jets ([review, Table III](https://www.engineering.upenn.edu/~lior/lior%20papers/Jet%20Impingement%20Heat%20Transfer%20Ch06-P020039.pdf)). More cells do not remove this error.
- **Small dimensions limit motors.** Changing a stepper's air gap from 0.12 to 0.15 mm cut the holding torque by 15 % ([study](https://journal.iem.pub.ro/rrst-ee/article/download/1366/554/12804)).
- **Radiation is not small at hotend temperature.** At 220 °C in a 25 °C room, with emissivity 0.9, it adds about 13 W/(m²·K) (own estimate). That is half of the published fan-off value. SolidCraft leaves it out.

A reduced model is valid only inside the range used to fit it. In one inverter study, a fixed linear model had about 5 % maximum error at constant forced flow, but 25 % with natural convection ([study](https://arxiv.org/html/2606.11226)). So store the valid range with each model, and warn when a run leaves it.

For every new study, solve three grids and halve the averaging window once. If the answer moves more than your tolerance, it is not ready.

## The V100 makes airflow fast, not everything

This computer has a Tesla V100 PCIe 32 GB, a GTX 1050 Ti, an i7-8750H with 6 cores and 32 GB RAM **[checked]**.

| Work | Speed or time | Kind |
|---|---|---|
| Antenna example, 109,650 cells, about 8.5 threads | 3.48 s; about 210 million cell-steps/s | **Measured** here by the research team |
| Small enclosure with heat, 1,629 cells, one thread | 5.04 s; about 0.1 million cell-steps/s; too small to scale up | **Measured** here |
| SolidCraft LBM on a V100, 1.8 million cells | 630 million cell updates/s | **Quoted**, project's own [changelog](../externals/solidcraft/companion/cfd-solvers-rs/CHANGELOG.md) |
| Best known LBM (FluidX3D) on V100 cards, 32-bit | 4,471 to 5,128 million cell updates/s | **Quoted** ([README](https://github.com/ProjectPhysX/FluidX3D)) |
| SolidCraft LBM, 256³ cells, 0.5 m box, air at 1 m/s | About 130 s for each simulated second, heat not included | **Estimated** from the 630 figure |
| OpenFOAM steady, 2 million cells, 6 cores | About 4 to 6 hours | **Estimated** |
| 2-D motor table, about 20,000 solves | About 1 hour on 6 cores, if one solve takes 1 s | **Estimated** |
| 3-D rotating motor | Overnight to days, up to about 1 million unknowns | **Estimated** |

The gap between 630 and about 5,000 suggests room to improve SolidCraft's GPU code, although its test used a small grid. Heat will probably become the slow part, because it is solved on the processor. So build with both options, `gpu` and `parallel`.

For tables and sweeps, run many small cases side by side, one per core. That uses this computer better than one very large case.

## Build in this order, with a test at each step

New file names are proposals. Existing files are linked.

**Step 1. Turn on the GPU solver.**
- *Build:* `cfd-solve` with `--features gpu,parallel`. Put it in its own target folder, because the start script would replace it with a version without the GPU. Point `SOLIDCRAFT_CFD_SOLVE` to it.
- *Touches:* [run-multiphysics.sh](../externals/solidcraft/scripts/run-multiphysics.sh).
- *Done when:* `cfd-solve cards` lists the V100, CT example 01 finishes, and `gpu_lattice.json` names the card and its speed. A passing GPU test alone proves nothing, because these tests pass silently when no card is found.

**Step 2. Make the emulated printer honest.**
- *Build:* an "exact" setting with both speed-up factors at 1. Read heaters and fans as `pwm_duty`. Wire the fans to the heat model.
- *Touches:* [machinetools.py](../embeddyn/mechatronics/gui/machinetools.py), [klipper_f407.emulation.yaml](../examples/mechatronics/emulations/klipper_f407.emulation.yaml), and the PID values in [klipper-f407.cfg](../examples/mechatronics/renode/klipper-f407.cfg).
  A comment in that file says that they were tuned for the 8 times faster hotend, so tune them again.
- *Done when:* with the heater and fan off, the hotend cools with a time constant of 168 s (14 J/K × 12 K/W) instead of 21 s, and Klipper heats without a fault.

**Step 3. Write the load case tool.**
- *Build:* read a saved run, apply the mapping, write JSON and Parquet, make the hash.
- *Touches:* new `embeddyn/mechatronics/loadcase.py` and `tests/mechatronics/test_loadcase.py`; uses [metrics.py](../embeddyn/mechatronics/metrics.py) and [runs.py](../embeddyn/mechatronics/gui/runs.py).
- *Done when:* the energy in the file equals the run's energy within 0.01 % for two window lengths, and the same input gives the same hash.

**Step 4. Close the first circle: CT anode.**
- *Build:* scan → `multiphysics.xray_anode.exposure` → run → fitted values for the Lab's tube model.
- *Touches:* new `gui/fieldlink.py`, copied from the pattern in [rffield.py](../embeddyn/mechatronics/gui/rffield.py); [machines.py](../embeddyn/mechatronics/gui/machines.py).
- *Done when:* both sides report 180 kJ of electron energy for one scan before the small X-ray and backscatter parts are removed, and the fitted model follows a different scan (for example 200 mA) within 5 %.

**Step 5. Printer hotend: steady sweep to reduced model.**
- *Build:* clean CAD of the hotend, a material table, steady runs at five fan speeds, and a fit of R(fan). Take C from mass and specific heat. No transient solver is needed for this.
- *Touches:* `fieldlink.py`; a fan-dependent path in [partkinds.py](../embeddyn/mechatronics/gui/partkinds.py), which today only scales a path linearly with its pin.
- *Done when:* a sixth fan speed, not used in the fit, agrees within 5 %; three grids agree within your tolerance; and Klipper holds temperature on the new model. Then compare with one measured cooling curve.

**Step 6. Add outside solvers for what SolidCraft lacks.**
- *Build:* small runners for OpenFOAM (radiation, jets) and CalculiX (stress). Each reads the exchange snapshot and the load case, and needs a mesher such as Gmsh or Netgen, because SolidCraft has no volume mesher.
- *Touches:* new `embeddyn/mechatronics/fields/openfoam.py` and `calculix.py`.
- *Done when:* the heated cavity is within 2 % of published values, a cantilever is within 2 % of the formula, and the hotend is solved again with radiation.

**Step 7. Send structural loads.**
- *Build:* add joint reaction force, acceleration and link pose as Lab outputs. Choose the worst moments, then solve stress. Send frequency content to the vibration study.
- *Touches:* [mechanism.py](../embeddyn/mechatronics/mechanism.py), `loadcase.py`, `calculix.py`.
- *Done when:* for every chosen moment, forces on a link add up to mass × acceleration within 1 %.

**Step 8. Add time tables and restart to `cfd-solve`.**
- *Build:* tables for power, inlet and fan speed; transient heat without buoyancy; save and load of the state. Later, add radiation and turbulent heat.
- *Touches:* `poly.rs`, `conjugate.rs`, `lattice.rs` and `CASE_FORMAT.md` in [cfd-solvers-rs](../externals/solidcraft/companion/cfd-solvers-rs/).
- *Done when:* a heated block follows the exact curve within 1 %, and a run stopped and restarted gives the same result as one full run.

**Step 9. Motor tables and back-EMF.**
- *Build:* an Elmer sweep for the arm motor, a table plant, and then a stepper. Emulate the stepper driver before any claim about chopping.
- *Touches:* new `fields/elmer.py`, [motors.py](../embeddyn/mechatronics/motors.py), [plants.py](../embeddyn/mechatronics/plants.py).
- *Done when:* open-circuit voltage from the table matches a direct Elmer run within 2 %, energy over a closed cycle balances, and one measured back-EMF curve is within 5 %.

**Step 10. Cables and emission, then live coupling only if needed.**
- *Build:* cable resistance, inductance and capacitance; real switching edges; cable current into the antenna study. For live coupling, use [preCICE](https://precice.org/docs/adapters/overview/), which has OpenFOAM and CalculiX adapters.
- *Done when:* two cable layouts are ranked in the same order by simulation and by a simple probe measurement.

Update the old guide together with steps 1 and 5.

## Risks and unknowns

| Risk | What to do |
|---|---|
| GPU speed and correctness here are unknown; the project claims only a channel test within 3 to 6 % | Step 1, then a heated cavity and a fan test |
| Buoyancy with zero gravity could give transient forced cooling without code changes. The input check allows it, but nobody ran it. | Try it on a block with an exact solution. Give every solid a density and specific heat, or its history is not physical. |
| The real CAD may need much repair: 82 to 85 % of bodies in the full GLB exports are closed | Start with the hotend, not the whole printer |
| An exact printer warm-up takes far longer in the Lab | Keep the fast setting for demos. Restore a saved state for tests, if the emulated part supports it. |
| OpenFOAM 1912 is old | Accept it for basic tests; choose a new version before you publish numbers |
| A good-looking fit can hide wrong physics | Always keep one test point out of the fit |
| No open, validated CT gantry or plywood kerf model was found | Present those results as studies, not predictions |

## Conclusion

The missing piece is a contract between two programs, not a bigger solver. Once a run can become a load case with energy, targets and a hash, each solver is only another reader of that file. SolidCraft can then improve at its own speed without blocking the Lab.

The most useful purchase is also small: a thermocouple, a way to spin a motor, and a cheap accelerometer. Each one removes more uncertainty than ten times more cells. If you do only one thing now, do steps 1 to 4. They need no new physics, and they show whether the circle works.
