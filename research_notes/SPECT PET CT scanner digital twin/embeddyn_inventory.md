# Embeddyn inventory for a SPECT/PET/CT scanner twin

Local code reading, 2026-12-31, main at `9861a478`. Nothing was run, built or changed. Paths are relative to the repository root.
Short forms: `EM/` = `embeddyn/mechatronics/`, `EX/` = `examples/mechatronics/`, `SC/` = `externals/solidcraft/`, `CFD/` = `SC/companion/cfd-solvers-rs/`.
"Tested" means a test file exists that covers it; the tests were **not** run for these notes.

## 1. What do the existing scanner-like examples contain?

### Takeaway
There are motion, control, light-curtain, tube-heat and magnet examples, but none makes a medical image. Four separate pieces look like scanner parts and are not connected to each other: a CAN/UART load test, a CT motion and tube-heat twin, a SPECT body-contour loop with real firmware, and SolidCraft's X-ray studies.

### Cited Findings

**Overview**

| Example | Firmware | Mechanics | Radiation physics | Image |
|---|---|---|---|---|
| `EX/ct-scanner/` | real MSPM0 firmware in detector rings; CAN side is behaviour models | none (set-points and an axis follower) | none | none |
| `EX/projects/ct-scanner/` | none | MuJoCo gantry, tilt, table lift, table travel | tube heat only | none |
| `EX/spect-body-contour.yaml` | real STM32L476 firmware | MuJoCo orbit and 2 radial heads | infrared beams only | none |
| `EX/light-curtain/` | scan algorithm in Python | geometric | infrared, one-bounce stray light | none |
| `EX/mri-magnet-quench.yaml` | none | none | magnet and helium | none |

**`EX/ct-scanner/`: a load test**
- "A dummy CT scanner as a load test ... not a model of any product"; "the two sides run as separate processes and do not exchange data: the test is about load, not about imaging" — [README](EX/ct-scanner/README.md)
- Motion side: one CANopen segment (1 Mbit/s) per axis for rotation, tilt, table height, table travel, two collimator blades, filter wheel — [generate.py](EX/ct-scanner/generate.py) (`AXES`, about line 30)
- Detector side: rings of LP-MSPM0C1104 boards with real `mspm0c1104-uartnet` firmware on one multi-drop UART line — [README](EX/ct-scanner/README.md)
- Largest measured level: 882 CAN nodes + 992 emulated MCUs, 332.5 s wall time, 9.5 GB. The CAN side ran 111x slower than real time, the rings 257x — [stress-results.md](EX/ct-scanner/stress-results.md)
- The CAN side is limited by one Python thread: "more cores do not help it" — [README](EX/ct-scanner/README.md)
- The hierarchical system file form is tested — [test_system.py:98-132](tests/mechatronics/test_system.py)

**`EX/projects/ct-scanner/`: the "CT scanner twin"**
- Generated from [machines.py:268-325](EM/gui/machines.py) (`ct_mechanics`, `ct_protocol`, `ct_tube`, `ct`). Macro step 1 ms — [ct-scanner.yaml:3](EX/projects/ct-scanner/ct-scanner.yaml)
- Gantry: bore 780 mm, source radius 600 mm, 24 detector-module boxes, tube mass 80 kg, tilt ±30°, ring speed drive, lift 0-450 mm, table 0-1700 mm, patient 90 kg as a box and a ball. Drives are ideal MuJoCo position/speed drives with a force limit; joint load and power are outputs — [ct_scanner_twin_gantry_part.py](EX/projects/ct-scanner/parts/ct_scanner_twin_gantry_part.py)
- Protocol: formulas for lift, table, tilt, ring speed, `beam` (0/1) and `tube_power` = kV x mA (120 kV, 250 mA, 0.5 s rotation, pitch 1, 40 mm collimation, 6 s scan) — [ct_scanner_twin_protocol_part.py](EX/projects/ct-scanner/parts/ct_scanner_twin_protocol_part.py)
- Tube: 3-node thermal model (anode, housing, cooler) with radiation and oil flow; a second "worn" tube and a `TwinMonitor` raise an alarm — [ct_scanner_twin_source_model_part.py](EX/projects/ct-scanner/parts/ct_scanner_twin_source_model_part.py), [plants.py:585](EM/plants.py)
- Firmware "none" — [projects/README.md:43](EX/projects/README.md). Tested: [test_machines.py:224-231](tests/mechatronics/test_machines.py)
- A closed loop to the field solver exists: a scan's load case → SolidCraft anode study → fitted values back into the Lab's tube — [fieldlink.py](EM/gui/fieldlink.py), [test_loadcase.py:139-281](tests/mechatronics/test_loadcase.py)

**SPECT body contour: the best closed-loop precedent**
- Real STM32L476 firmware in Renode scans 32 IR beams (2 heads x 16) at 200 us per beam and drives both heads in until a beam breaks; a touch pad makes it retract and latch a fault; MuJoCo moves the gantry and casts the beams. Macro step 100 us, 10.5 s run — [spect-body-contour.yaml](EX/spect-body-contour.yaml), [main.c](EX/firmware/body-contour-l476/main.c)
- Phantom: ellipsoid torso, two capsule arms, a box couch. Joints: orbit hinge and two radial slides. **No table motion and no collimator** — [spect-body-contour.xml:19-114](EX/mujoco/spect-body-contour.xml)
- Head-to-patient clearance is computed as ground truth — [spect-body-contour.yaml](EX/spect-body-contour.yaml) (`clearance`)
- Head speeds are read from fixed RAM addresses of the firmware, not from a motor drive — [renode-body-contour.yaml](EX/bindings/renode-body-contour.yaml)
- Tests found for this project are design-rule checks ([test_drc.py:178, 214](tests/mechatronics/test_drc.py)); the Python bench has its own tests ([test_light_curtain_bench.py](tests/mechatronics/test_light_curtain_bench.py)). No test that runs the full Renode + MuJoCo loop was found.

**Product-faithful dsPIC version: partly there**
- dsPIC30F5011 core and peripherals run in Renode, including 2 CAN, ADC, SPI, UART and PWM. The real product firmware runs without illegal opcodes, at 1.5-4.7 MIPS on the development host — [body-contour-dspic.md](docs/project/body-contour-dspic.md)
- Planned, not built: iC-NT and iC-ME chain models, the light link, the master/slave scenario — [body-contour-dspic.md](docs/project/body-contour-dspic.md) (status line). A search for `iC-NT`, `iC-ME`, `LightLink` in `externals/renode` `*.cs` and `*.repl` finds nothing.

**Light-curtain bench**: headless Python; LED/receiver coupling, scan algorithms, sweeps, a generated Webots world — [light-curtain-bench.md](docs/reference/light-curtain-bench.md), `EM/lightcurtain/`

**Other named folders**

| Folder | What it is | Use for the scanner |
|---|---|---|
| `EX/mri-magnet-quench.yaml` | superconducting magnet, helium vessel, room oxygen (`EM/cryo/plant.py`) | only for PET/MR; pattern for a service/safety scenario |
| `EX/cluster/conveyor-hall.yaml` | 4 Python lines on 2 gRPC nodes, 2 x 20,000 drives as GPU ensembles, 1 ms step | pattern for multi-host runs |
| `EX/hil/safe-motor.yaml` | output limits, slew, watchdog, arm token | safety policy for a bench |
| `EX/fpga/` | `servo_drive`, `soft_mcu` (PicoRV32), `spi_bridge` | see section 2 |
| `EX/digital-twin/` | requirements, signal mapping, uncertainty YAML (shaft speed, motor current) | evidence pattern only |
| `EX/controls/` | DC motor LQI and heater PID designs | pattern only |
| `EX/projects/` | about 30 complete machines; ct-scanner is the only imaging one | mechanisms, firmware joints |

### Inferences
- The CT twin already has the right axes for "patient table lift" and "horizontal actuator", but as ideal drives. Motor, gearbox, encoder, brake and firmware would have to be put behind the same pins. `machines.py` has this pattern for a robot joint (firmware or formula behind the same pins; `_joint`, `joint_firmware`).
- The four pieces use different geometry and different steps (100 us, 1 ms), so joining them is new work.

### Gaps
- Whether these examples run today was not checked (no runs allowed).

## 2. Which building blocks can be reused?

### Takeaway
Motion, buses, FPGA-beside-MCU, faults, load cases and multi-host runs can be reused. The most important find is SolidCraft's `xray_scintillator` Monte Carlo for a CT detector pixel. It is limited to 16-200 keV and one crystal array, so it does not cover PET's 511 keV or a patient.

### Cited Findings

**Physics that already exists in SolidCraft (submodule at `372538f25`)**

| Study / case | What it does | Limits |
|---|---|---|
| `xray_scintillator` | photon-by-photon Monte Carlo in crystal pixels: absorption, K fluorescence, Compton, coherent scatter; light to photodiodes; crosstalk, DQE, photocurrent, noise per reading | one endless array; up to 20 M photons; 16-200 keV |
| `xray_anode_heat` | focal spot, track, anode, housing temperatures over a list of exposures | 32 exposures, 2000 phases |
| `xray_tube_steering` | magnet moving the focal spot; X-rays through the opening | no eddy currents, no space charge |
| `particle_transport_slab` | layered slab transport with dose by depth | generic constants per layer, not element data |
| `particle/transport.rs` (library) | box regions, BVH, processes, sensitive detectors, dose grid, SAR | "Geant4-style", boxes only |
| `raytrace3d`, room light | optics among bodies, light leaking on the detector | visible/IR |

- Scintillator physics, limits and presets: [scintillator.rs:1-85](CFD/src/case/scintillator.rs). Materials include GOS, CsI, CdWO4, **LYSO**, tungsten, lead, water, PMMA, and any compound of the 18 fitted elements
- Cross sections are fits to EPICS2025, 16 to 200 keV, for 18 elements: H C N O Al Si S Ar Ti Cu Y Cd I Cs Gd Lu W Pb. **Not included: Na, P, Ca, Zn, Ge, Te, Tl, Bi** — [attenuation.rs:1-13](CFD/src/case/scintillator/attenuation.rs)
- Stated as not modelled: patient scatter (the object only attenuates), afterglow, electron range, readout electronic noise — [multiphysics-workspace.md:943-966](SC/docs/multiphysics-workspace.md)
- CPU parallel through rayon; no GPU path seen in this file — [scintillator.rs:832-1031](CFD/src/case/scintillator.rs)
- 8 test functions, among them Beer-Lambert, K-edge crosstalk and measured tube hardness — [tests/scintillator.rs](CFD/tests/scintillator.rs)
- Generic transport: [transport.rs:1-4](CFD/src/particle/transport.rs) (1022 lines); used by one case path, [physics.rs:24, 342](CFD/src/case/domains/physics.rs)
- 51 CT-scanner-themed solver cases (gantry air, HV inverter, slip-ring link, patient dose, detector supply, noise ...). "None is validated against a measured scanner" — [ct-scanner/README.md](CFD/examples/ct-scanner/README.md)
- From the Lab only the **anode** study is wired in; a search for `scintillator` in `embeddyn/**/*.py` and `*.js` finds nothing — [fieldlink.py](EM/gui/fieldlink.py)

**Motion and mechanics** (implemented, tests present)

| Block | Where | Note |
|---|---|---|
| Motors: brushed DC, PMSM, BLDC, induction, vibration, ultrasonic | [motors.py:100-531](EM/motors.py), `test_motors.py` | PMSM takes inverter duties, dq volts or FOC current references |
| Encoders: incremental, linear scale, hall, absolute, sin/cos; decoder code | [encoders.py](EM/encoders.py), `test_encoders.py` | |
| Drivers: H-bridge, stepper, FOC, servo drive, contactor, frequency converter | [drivers.py:27-579](EM/drives/drivers.py) | |
| Movers: linear actuator, stepper, solenoid, pump, valve, bus servo | [movers.py:57-541](EM/drives/movers.py) | |
| Brake | [programs.py:58](EM/drives/programs.py) | a friction load; no electromagnetic fail-safe holding brake found |
| Belts, gears, racks, worms, screws, ropes, springs with forces | [belts.py](EM/drives/belts.py), [couplings.py](EM/couplings.py) | |
| Mechanisms (MuJoCo), at most 200 links | [mechanism.py](EM/mechanism.py) (`MOST`) | cameras, lidars, clearance |
| Cables over moving joints and their life | `EM/leads.py`, `EM/flexlife.py` | for table cables; no slip-ring part found |
| Supplies, mains, batteries | [supplies.py](EM/drives/supplies.py) | low-voltage; no kV generator part |

**Buses**
- CANopen: NMT, SDO, PDO, heartbeat, EMCY, decoder; `AxisNode` reports device type 402 (servo) — [canopen.py](EM/comms/canopen.py), [boards.py:41-211](EM/comms/boards.py)
- Also CAN, I2C, SPI, UART/Modbus, Ethernet/Modbus-TCP, wireless — `EM/comms/`
- **EtherCAT is missing**: only the EtherType name in the decoder ([ethernet.py:29](EM/comms/ethernet.py)), an open question in [SYSTEM_WORKBENCH.md:323](docs/SYSTEM_WORKBENCH.md) and comments in the F28388D platform files
- Channel noise, loss and crosstalk on event topics — `EM/comms/medium.py`

**FPGA/HDL**
- A design runs as a compiled Verilator model beside the MCU, from RTL, netlist or an Artix-7/Spartan-7 image. Its links to the firmware are SPI, UART and GPIO lines; no pad or routing delays — [fpga/__init__.py:1-44](EM/fpga/__init__.py)
- `servo_drive` is the strongest template for an axis controller: F28M35H52C1 with a Cortex-M3 (CANopen node, CiA 402 states) and a C28x (20 kHz control) plus an XC7A35T from its bitstream; two axes, dead time, watchdogs, emergency stop. In the Lab the FPGA clock is scaled to 0.02 because a PC cannot follow 20,000 periods/s live — [servo_drive/README.md](EX/fpga/servo_drive/README.md)
- OpenHDL Designer workspace — [hdl.py](EM/gui/hdl.py)

**Electronics**
- One continuous ngspice transient across all steps (libngspice); one instance per process unless isolated — [ngspice_shared.py:1-30](EM/adapters/ngspice_shared.py)
- Circuits present: H-bridges, motor speed, IR curtain channel, 555, logic, night light — `EX/circuits/`. **No HV generator, SiPM/PMT, charge amplifier, TIA/ADC or TDC circuit.**

**Ray tracing and image pipeline precedents**
- Infrared beam physics: angular profiles, shot noise, settling, comparator — [optics.py](EM/optics.py)
- Exact, vectorised ray casting on boxes, spheres, ellipsoids, cylinders, capsules, in NumPy — [lightcurtain/scene.py](EM/lightcurtain/scene.py)
- Cameras on a mechanism: rendered in a separate process; the event carries only `{frame, width, height}`, the pixels stay in the plant or go through a shared folder of files (8 kept) to the emulated MCU — [cameras.py:1-51, 249-340](EM/cameras.py)
- Recording to MP4/AVI and Motion-JPEG stream — [pictures.py](EM/gui/pictures.py)

**Runtime and engineering**

| Block | State | Where |
|---|---|---|
| Multi-host over gRPC, GPU per instance, failover, parallel stepping | implemented, tested | `EM/cluster/`, [cluster.md](docs/guides/cluster.md), `test_cluster.py` |
| GPU ensembles of **linear** state-space plants (own PTX, needs only the driver) | implemented | [cluster/gpu.py](EM/cluster/gpu.py), [gpu_ensemble.py](EM/adapters/gpu_ensemble.py) |
| Job queue, sweeps | implemented | `EM/distributed/` |
| Faults: stuck, offset, gain, noise, drift, dropout on signals | implemented, tested | [faults.py](EM/faults.py) |
| Verification: energy, convergence, golden, scenarios | implemented, tested | [verification.py](EM/verification.py) |
| Tolerance Monte Carlo and Sobol | implemented, tested | [tolerance.py](EM/tolerance.py) |
| Power by subsystem | implemented, tested | [power.py](EM/gui/power.py), `test_power.py` |
| Load cases to field solvers | implemented, tested | [loadcase.py](EM/loadcase.py) |
| Cooling (fans, heat pipes, processors) | implemented for a laptop | [cooling.py](EM/cooling.py) |
| FMI import (2.0/3.0) and export (3.0) | implemented, tested | [fmu.py](EM/adapters/fmu.py), [fmi_export.py](EM/fmi_export.py) |
| Real hardware in a run (serial, probe, CAN), disarmed by default | implemented | [hil/real.py](EM/hil/real.py) |
| Artifact store by SHA-256 | implemented | [artifacts.py](EM/storage/artifacts.py) |

- Conflict between sources: [SYSTEM_WORKBENCH.md](docs/SYSTEM_WORKBENCH.md) says of HIL "nothing drives real hardware from a run", while [hil/real.py](EM/hil/real.py) describes exactly that. The code is probably newer than the page (inference).
- An earlier report's rule: do not step the emulator and field solver together; record, solve offline, send back a fitted model — [Machine emulation to multiphysics.md:3](<reports/Machine emulation to multiphysics.md>)

### Inferences
- 140 keV (Tc-99m SPECT) lies inside the 16-200 keV fits; 511 keV (PET) lies outside. Higher-energy cross sections would be needed for PET, and collimator septa, NaI and energy resolution for SPECT. The missing elements (next to the cross-section line above) also rule out NaI, CZT, BGO and real bone today.
- The scintillator study can supply a detector response table (crosstalk, gain, noise by energy) for a fast projector, which matches the "solve offline, use a fitted model" rule.
- The GPU ensemble backend cannot do photon transport; it only steps linear systems.

### Gaps
- Whether `transport.rs` could take real photon data without large changes was not examined.
- `nvidia-smi` on this host currently fails with "Driver/library version mismatch" (NVML 580.196), so GPU work may not start until that is fixed. Its cause was not looked into.

## 3. How does a plant or simulation backend plug in, and what blocks detector data?

### Takeaway
Three easy ways in exist: a Python plant, an `Engine` class, or any external program. All exchange **scalar floats once per macro step**. Bulk detector data needs a side channel: arrays kept in files or shared memory, with only a small event on the bus.

### Cited Findings

**Interfaces**

| Way in | Contract | Where |
|---|---|---|
| Python plant (ODE) | `inputs`, `outputs`, `states`, `derivatives`, `output`; RK4 substeps (default `max_step` 1e-4 s); optional `integrate`, `advance`, `receive`, `pop_events` | [python_model.py](EM/adapters/python_model.py) |
| `Engine` (own time steps) | `start(values)`, `step(now, until, values)`, `stop()`; optional `save`/`load`; `own_process = True` isolates it | [engine.py](EM/adapters/engine.py) |
| Plugin | `plugin.backend("engine:Solver", ...)`, plus its own workspace page, parts, checks | [plugins.md](docs/guides/plugins.md) |
| "Program" plugin | any executable; text lines `step 0.1 10.0` → numbers; 20 s answer limit by default | [plugins.md:44-70](docs/guides/plugins.md) |
| Adapter | `SimulatorAdapter.start/step/stop`, `StepResult(outputs: dict[str, float])` | [base.py](EM/adapters/base.py) |

- "A simulator gets values once per step of the project. It cannot ask for a shorter step in the middle of one" — [plugins.md:211](docs/guides/plugins.md)
- Fixed macro step; multi-rate activation per instance; optional parallel stepping of instances due together — [orchestrator.py:110-190, 256-303](EM/orchestrator.py), [scheduler.py:55-104](EM/runtime/scheduler.py)
- Steps in use: 100 us (SPECT contour), 1 ms (CT twin), 5 ms (magnet) — the YAML files above

**What blocks high-rate detector data**

| Place | Limit | Evidence |
|---|---|---|
| Signal type | continuous and discrete signals are forced to `float`. `data_type` exists but outside `model.py` only the compiler copies it out | [orchestrator.py:312-326](EM/orchestrator.py), [model.py:32-43](EM/model.py), [compiler.py:138](EM/compiler.py) |
| Domains | firmware, mechanical, electrical, thermal, environment; no "radiation" or "imaging" | [model.py:16-21](EM/model.py) |
| Telemetry | one float64 row of **all** signals per macro step (Parquet with zstd, else JSONL) | [telemetry.py](EM/storage/telemetry.py) |
| Events | one JSON text line each; the file is opened again for every event | [telemetry.py](EM/storage/telemetry.py) (`StructuredRecordWriter.append`) |
| Event queue | Python heap and log; the log is trimmed above 50,000 entries | [orchestrator.py:355-374](EM/orchestrator.py), [events.py](EM/runtime/events.py) |
| Lab session | keeps every row and every event in Python lists for the whole run | [session.py:32-40, 306-308](EM/gui/session.py) |
| Lab history | 200 unnamed runs, 1 GiB in all; the page gets at most 50,000 rows | [runs.py:22-26](EM/gui/runs.py) |
| Worker process | `multiprocessing` pipe, 10 s default time limit | [worker.py:74-100](EM/runtime/worker.py) |
| Cluster | numbers as a map of doubles, all else as JSON strings; 256 MB per message; 30 s step limit | [protocol.py:228-273](EM/cluster/protocol.py), [client.py:48-54](EM/cluster/client.py) |
| Checkpoint | JSON-serialisable state | [base.py](EM/adapters/base.py) (`checkpoint`) |
| Emulation speed | rings of about 124 MCUs ran up to 257x slower than real time | [stress-results.md](EX/ct-scanner/stress-results.md) |

**Viewers**
- Existing: oscilloscope/plots, WebGL 3-D (`render3d.js`, `gl3d.js`), RF field view (`rffield3d.js`), camera pictures. A search for `3DTexture`, `Data3D`, `sampler3D` in `EM/gui/static` finds nothing, so there is no volume renderer.

### Inferences
- At a 0.5 s rotation, a 1 ms macro step gives only 500 steps per turn. A CT with more views per turn needs a finer step or, better, an engine that computes many views inside one macro step from interpolated gantry and table positions.
- Per-photon or per-coincidence events cannot go through the event queue. PET/SPECT singles rates are far above what one JSON line per event in Python can carry.
- Practical design, following the camera precedent: an `Engine` (own process, GPU) takes angle, table, kV, mA and collimator state as floats, writes blocks of projections or list-mode data to a binary file, and gives back scalars (count rate, dead time, dose rate) plus one event per block with path, offset, shape and hash. Reconstruction runs as a second engine or after the run.
- The orchestrator does not need rewriting for this. What is needed is an agreed bulk-data reference type, storage beside the run, and a viewer.
- Emulate a few detector boards as firmware and model the rest statistically; a full detector as emulated MCUs is too slow.

### Gaps
- Throughput of the pipe, gRPC and event paths was not measured.

## 4. Is there any radiation transport, reconstruction, DICOM or volume viewer code?

### Takeaway
embeddyn itself has none. SolidCraft has limited radiation transport (previous section). Reconstruction, sinograms, DICOM, voxel phantoms, nuclear-medicine sources and volume viewing are absent everywhere searched.

### Cited Findings
- Search A, whole words, case ignored, in `embeddyn/`, `examples/`, `tests/`, `tools/`, `agents/`: `dicom, sinogram(s), backprojection, OSEM, MLEM, FBP, FDK, positron, PET/CT, SiPM, scintillator(s), photomultiplier, geant4, opengate, tomographic, hounsfield, listmode, list-mode` → **0 hits**
- Search B, `gamma camera` or `SPECT camera/head/body` in `embeddyn`, `examples`, `tests` → 8 files, all light-curtain or body-contour ones (`optics.py`, `spect-body-contour.yaml`, its firmware, model, bindings and Renode files, `spect-curtain.yaml`)
- Search C, in `SC/`: `dicom` only in vendored Windows bindings; `sinogram|backproject|OSEM|MLEM|tomograph` only in locale files, vendored libraries and one README word; `positron|annihilat|gamma camera|radionuclide|technetium` gives one vendored file and one unrelated geometry file
- Search D, `dicom|sinogram|scintillat|tomograph|geant4|positron` in the submodules `renode`, `openhdl-designer`, `pyontrust`, `astro_ui_designer`, `pin_configurator` → no hits. The other submodules were not searched.
- Many "X-ray" hits in embeddyn mean **Project X-Ray**, the FPGA bitstream database (`XRAY_DB`), not radiation — [test_fpga.py:155](tests/mechatronics/test_fpga.py)
- "phantom" means the MuJoCo/bench primitives (torso ellipsoid, arm capsules) — [lightcurtain/scene.py](EM/lightcurtain/scene.py)
- Earlier note, consistent: "No CT image reconstruction or patient scan case type appears in the case list" — [solidcraft_solvers.md:27](<research_notes/Machine emulation to multiphysics/solidcraft_solvers.md>)

**Status by subsystem of a SPECT/PET/CT**

| Subsystem | Implemented | Partly there | Missing |
|---|---|---|---|
| CT gantry rotation, tilt | MuJoCo twin | drive behind it | bearing, unbalance control, slip ring part |
| Patient table lift and travel | twin axes, motor/screw parts | wiring motors, encoders, firmware to them | holding brake, table sag, collision interlock |
| SPECT heads, body contour | STM32 loop | dsPIC version | collimator, head swivel, table in the scene |
| X-ray tube and generator | tube heat, steering, spectrum model | HV inverter as a solver case | HV generator co-simulation, kV/mA control firmware |
| Collimator, filter | CAN set-points | | geometry acting on a beam |
| CT detector | pixel physics (offline) | UART ring load test | data acquisition chain, panel readout |
| PET detector | LYSO as a material, up to 200 keV | | 511 keV physics, SiPM, timing, coincidence |
| SPECT detector | | | crystal at 140 keV with collimator, PMT/CZT, energy window |
| Patient | primitive shapes | | voxel phantom, materials, activity, motion |
| Projection and photon transport in a patient | | generic box transport library | patient-scale transport, scatter |
| Reconstruction and corrections | | | all (FBP/FDK, iterative, attenuation, scatter, normalisation) |
| Image output and viewing | | camera picture path | DICOM, slice and volume viewer, image-quality metrics |
| Console and scan workflow | UI designer, scan protocol as formulas | | acquisition sequence, dose and safety logic |

### Inferences
- The missing half is the imaging chain. The mechatronic half mostly needs connecting.

### Gaps
- Untracked or ignored files and `~/.local/share/embeddyn` were not searched (the latter by instruction).

## 5. Which emulated processors suit the controllers?

### Takeaway
The range is wide enough for every controller role except EtherCAT nodes and large FPGAs or SoC FPGAs in the detector path.

### Cited Findings
- "supported" is the repository's own label; depth of peripheral coverage per chip was not checked — [popular-parts.md](docs/reference/popular-parts.md)

| Role | Candidates with a platform file | Evidence |
|---|---|---|
| Gantry and table servo drives | F28M35H52C1 (working two-axis example), F28379D, F28388D, F28P650DK, F280049C, F28335; dsPIC33 family | `externals/renode/platforms/cpus/ti/`, `.../microchip/`, [servo_drive](EX/fpga/servo_drive/README.md) |
| SPECT head / body contour | STM32L476 (working), dsPIC30F5011 (runs product firmware) | section 1 |
| Generator control | C2000 parts above, STM32H743/H723 | [popular-parts.md:45, 64, 72](docs/reference/popular-parts.md) |
| Motion supervisor / CANopen master | STM32H743/H747/H753, i.MX RT1062/RT1176, SAM E70/V71, XMC4500 | [popular-parts.md:45-261](docs/reference/popular-parts.md) |
| Detector module microcontroller | MSPM0C1104 (124 per ring tested) | [stress-results.md](EX/ct-scanner/stress-results.md) |
| Detector FPGA | Artix-7/Spartan-7 images, iCE40, ECP5, Spartan-6, Gowin and others | [docs/tools/index.md](docs/tools/index.md) (FPGA emulator row) |
| Acquisition / console computer (Linux-class) | Zynq-7000, ZynqMP, AM3358, PolarFire SoC, i.MX8M | `externals/renode/platforms/cpus/` |

- F28388D is listed with EtherCAT, but in the platform files EtherCAT appears only in comments — `externals/renode/platforms/cpus/ti/tms320f28388d.repl:4`
- XMC4700 is marked missing — [popular-parts.md:313](docs/reference/popular-parts.md)

### Inferences
- Recommended starting set: C2000 + Artix-7 (existing `servo_drive`) for ring and table, STM32L476 for body contour, STM32H7 as supervisor on CANopen, and a handful of MSPM0 or FPGA models for the detector.

### Gaps
- PCIe, high-speed serial (LVDS, optical slip-ring link) and Gigabit streaming from an emulated FPGA were not found in the FPGA bridge description, which names only SPI, UART and GPIO.
- Whether Linux boots on the listed SoC platforms here was not checked.
