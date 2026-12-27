# Data of the emulated machines, and what field solvers would need

Paths: `M/` = `/media/riko/model_store/GIT_/embeddyn/embeddyn/mechatronics/`, `EX/` = `/media/riko/model_store/GIT_/embeddyn/examples/mechatronics/`, `SC/` = `/media/riko/model_store/GIT_/embeddyn/externals/solidcraft/`. Source read at commit caeefaab. No Lab, simulation or solver was started. Items marked "checked" come from read-only scripts that called the project's own functions or loaded its files.

## 1. Which signals does each machine produce, and are they computed or idealised?

### Takeaway
Motion and joint loads are computed by rigid-body dynamics. Heat is computed by lumped models. Most electrical quantities are ideal or aggregated. Only the robot arm has a current and voltage per motor. All values are scalars, sampled once per system step (0.5 to 5 ms).

### Cited Findings
**Common to all mechanisms**
- Outputs are joint angle (deg) or position (mm); speed only with `speed`; load (N*m or N) only with `load`; pose and speeds of a free body; `touch` in N; `power` in W — [Source](M/mechanism.py:229-236)
- `_load` is MuJoCo's actuator force on the joint (`qfrc_actuator`), not a bearing reaction — [Source](M/mechanism.py:432)
- `touch` sums only the normal contact force. `power` sums absolute force times speed — [Source](M/mechanism.py:448-458)
- MuJoCo takes 2 ms steps by default, or finer when the co-simulation step is finer — [Source](M/mechanism.py:332,495-498)

**Robot cat (RC servos)**
- Checked: `servo_cat_body` has 14 links, 1.394 kg, 13 joints, 58 outputs: 13 joint angles, 13 joint loads, 4 foot forces, body pose and speeds, `power`, and 14 cable-life values — [Source](M/gui/machines.py:164-210)
- The seeing cat steps at 5 ms, with STM32H747 firmware — [Source](M/gui/machines.py:250)
- Servos are position drives with a torque limit and a linear speed-torque line (MG996R 1.08 N*m, MG90S 0.216 N*m). There is no motor current per servo — [Source](M/gui/machines.py:144-152)
- Battery current is an aggregate: (computer + mechanical power / 0.75) / voltage. `loss` is computed the same way — [Source](M/gui/machines.py:69-83)
- An electrical RC servo model with current and motor voltage exists, but the machine does not use it — [Source](M/plants.py:197-282)

**3-D printer (Voron V0.2, Klipper)**
- System step 2 ms — [Source](M/gui/machinetools.py:170). Emulator quantum 0.5 ms — [Source](EX/emulations/klipper_f407.emulation.yaml:9)
- Firmware outputs: belts `a`, `b`, `z`, `feed` in mm, `hotend_heater`, `bed_heater`, `hotend_fan`, `part_fan` — [Source](EX/emulations/klipper_f407.emulation.yaml:17-25)
- The two fan signals are not wired to anything in the system — [Source](M/gui/machinetools.py:162-167)
- Heaters and fans are read as pin level (`digital_out` = `gpio_state`), one sample per step. The `pwm_duty` kind, which integrates the real edges, already exists — [Source](M/boardkit/emulations.py:53-54), [Source](M/adapters/renode.py:1170-1190)
- Step pulses are only counted into a position; pulse times are not output — [Source](M/peripherals/MachineTools.cs:68-116). The TMC2209 driver is not emulated — [Source](EX/renode/klipper-f407.cfg:2-3)
- Checked: outputs of the mechanism are position and speed of bridge, bed and head, `power`, six cable-life values, `part_volume` (mm3), `part_height` (mm). No joint load — [Source](M/gui/machinetools.py:118-143)
- Heat is two lumps: hotend 14 J/K divided by 8, 12 K/W; plate 190 J/K divided by 25, 2.2 K/W. **Heating is deliberately 8 and 25 times too fast** — [Source](M/gui/machinetools.py:147-150)
- Heater power is 40 W and 60 W times the pin level — [Source](M/gui/machinetools.py:161)

**Laser cutter (OLSK Small Laser V2, grblHAL)**
- System step 2 ms — [Source](M/gui/machinetools.py:80). Outputs `x`, `y` (mm), `laser` duty, `lines`, `errors`, `state` — [Source](EX/emulations/grblhal_f446.emulation.yaml:9-25)
- `laser` is the duty set in the timer registers, not measured edges — [Source](M/peripherals/MachineTools.cs:272-311)
- Light = 40 W x duty, with a lid interlock. No tube voltage, current, efficiency or cooling — [Source](M/gui/machinetools.py:77)
- Checked: mechanism outputs are positions and speeds of gantry and head, lid angle, `power`, two cable-life values, `plate_cut` and `plate_marked` (mm). No joint load — [Source](M/gui/machinetools.py:44-66)
- The burn model is dose = energy / distance against a threshold (0.8 J/mm, spot 0.3 mm). Heat does not spread — [Source](M/works.py:10-16)

**CT scanner**
- Checked: 49 links, 1675 kg, 10 outputs: lift, tilt, table and ring position with load, ring speed, `power` — [Source](M/gui/machines.py:268-284)
- Scan: 0.5 s per turn, 120 kV, 250 mA. Voltage and current are constants; signals are `tube_power` (W) and `beam` (0/1), an ideal rectangle — [Source](M/gui/machines.py:285-293)
- Tube heat is computed with three lumps: anode 350 J/K, housing 12 000 J/K, cooler 6000 J/K, with radiation, oil flow and convection — [Source](M/gui/machines.py:296-302)
- `EX/ct-scanner/` is something else: a CAN and MCU load test, "not a model of any product", whose two sides do not exchange data — [Source](EX/ct-scanner/README.md:1-12)

**Humanoid**
- Checked: 19 links, 45.75 kg, 18 joints, 51 outputs: angle and load per joint, body pose and speeds, two foot forces, `power` — [Source](M/gui/machines.py:36-68)
- Total loss is split equally over 18 motors. Lumps: motor 60 J/K, case 400 J/K — [Source](M/gui/machines.py:86-89)
- No step is given, so the project default of 1 ms applies — [Source](M/gui/labsettings.py:64)

**Robot arm (firmware version)**
- 1 ms step. Per joint: command, angle, speed, torque, temperature, current, power, fault — [Source](M/gui/machines.py:321-334)
- Current is computed with inductance (L di/dt), so it is the best electrical signal of the six machines — [Source](M/plants.py:166-194)
- The H-bridge uses the average duty, so there is no switching ripple — [Source](M/plants.py:285-308)
- Winding heat is one lump with temperature-dependent resistance; that resistance is not wired back to the motor — [Source](M/plants.py:95-127), [Source](M/gui/machines.py:334)

### Inferences
- Loads sampled at 1, 2 and 5 ms hold content up to 500, 250 and 100 Hz at most. Step-pulse, PWM and gear-mesh excitation is above that.
- Changing the printer's heaters and fans to `pwm_duty` looks like an edit of the emulation file only. It was not tried.
- Position drives for the stepper axes imply no missed steps and no resonance from phase currents.

### Gaps
- No kept Lab run of these six machines was found, so no real signal range is quoted.
- Motor models with phase currents (PMSM, BLDC, induction) exist in `M/motors.py`, but none is a stepper and none is used by these machines.

## 2. What geometry exists, and can it become solids for SolidCraft?

### Takeaway
Printer and laser have real CAD outside the repo. Use the STEP files or the full GLBs, not the thinned link meshes. The other four machines are only boxes, cylinders and balls. No machine carries a material.

### Cited Findings
- A mechanism part is a box, cylinder or ball with size, place, turn, mass, colour. No density or material field — [Source](M/mechanism.py:40,130-140)
- The CAD model of a link is only drawn; physics uses the simple shapes — [Source](M/mechanism.py:633-637)
- Vendor files: `OLSK_Small_Laser_V2.step` (64.9 MB), `voron-0.step` (179 MB) and their GLB exports — [Source](/media/riko/model_store/vendor/open_machines)
- Link meshes: `~/.local/share/embeddyn/machines/<machine>/<link>.glb`, metres, y up — [Source](M/gui/openmachines.py:70-80)
- Making them drops small parts, clusters vertices and merges bodies by paint colour, so part names are lost — [Source](M/gui/openmachines.py:139-172,207-227)
- Checked, by the test that every edge belongs to exactly two triangles after welding at 0.001 mm:

| File | Closed bodies | Triangles |
|---|---|---|
| Full laser GLB | 449 of 549 (82 %) | 3.52 million |
| Full printer GLB | 2860 of 3348 (85 %) | 9.07 million |
| Thinned laser links | 2 of 53 primitives | - |
| Thinned printer links | 3 of 66 primitives | - |

- Rules that map CAD parts to moving links exist and are reusable — [Source](M/gui/openmachines.py:46-62)
- Licences: laser CERN-OHL-W-2.0, printer GPL-3.0 — [Source](M/gui/openmachines.py:38,55)
- SolidCraft has a live "leave out small parts" step for studies — [Source](SC/crates/engine/src/cmd/multiphysics.rs, command `multiphysics.model.leave_out_small`)
- Cables: path points per link, bend as an elastic rod, strand count and diameters per wire type — [Source](M/leads.py:3-22), [Source](M/flexlife.py:31-46)
- Cable outputs are life left (%) and, if asked, bend radius (mm). No current, voltage or temperature — [Source](M/leads.py:376-378)
- Checked: cat 20 cables (14 cross a joint), laser 13 (2), printer 16 (6). The other three have none — [Source](M/leads.py)

### Inferences
- Cat, humanoid, arm and CT primitives can be built directly as solids. Overlaps need a boolean step, and the shapes are too coarse for detailed flow or stress.
- STEP is the better source: SolidCraft keeps exact faces and names, needed to attach loads.
- Conductor cross-section follows from the strand data, so cable resistance and Joule heat can be derived once a current is known.

### Gaps
- The edge test does not exclude self-intersections or overlaps between bodies.
- Whether the STEP bodies carry usable part names and materials in SolidCraft was not checked.

## 3. How are runs recorded, and can a slow solver take part?

### Takeaway
Runs are tables of scalars with a time column, easy to export. A solver can sit in the loop only as a blocking step without iteration, so detailed CFD or EM belongs outside the loop, on recorded windows.

### Cited Findings
- One row per macro step; time = k x step — [Source](M/orchestrator.py:119-191)
- Command-line runs: Parquet (or JSONL without pyarrow), 64-bit scalars, plus events — [Source](M/storage/telemetry.py:9-138)
- Lab runs: `~/.local/share/embeddyn/runs/<id>.json` and `.npz` with names, units, file hashes; the store keeps at most 200 unnamed runs, about 1 GiB — [Source](M/gui/runs.py:1-27,130-149)
- Whole-system state can be saved and restored — [Source](M/orchestrator.py:444-481); stored as JSON checkpoints — [Source](M/runtime/checkpoints.py:15-30)
- Work maps (dose, bead height) stay in memory and go out as pictures, not data — [Source](M/works.py:78-111)
- Domain order: firmware, electrical, mechanical, thermal, environment — [Source](M/runtime/scheduler.py:11-17)
- An instance step must divide the macro step, so it cannot be slower than it — [Source](M/runtime/scheduler.py:67-91)
- The `convergence` option iterates only signal couplings, not solver steps — [Source](M/orchestrator.py:398-421)
- A step call blocks. Isolated adapters have a 30 s default timeout (`worker_timeout`) — [Source](M/factory.py:281-293)
- FMU import: FMI 2.0 and 3.0 co-simulation, Real/Float scalars only — [Source](M/adapters/fmu.py:18-19,79-89)
- FMU export: FMI 3.0, one Python plant file using only the standard library — [Source](M/fmi_export.py:19-21)
- The `ngspice` adapter starts an external program per step from a template: a pattern for other solvers — [Source](M/adapters/ngspice.py:18-45)
- The `replay` adapter plays a CSV back as signals, held or linear — [Source](M/adapters/replay.py:1-18)
- Statistics (peak, rms, mean, integral) are available for a run — [Source](M/metrics.py:37). Load-cycle counting exists for cables — [Source](M/flexlife.py:205-224)

### Inferences
- Three practical couplings, cheapest first:
  1. Recorded window to mean, rms or peak load, then a steady study.
  2. A study sweep fitted to a small model, used as a Python plant (thermal paths already accept a 0..1 pin for a fan or pump, `M/gui/partkinds.py`).
  3. A solver result per step returned through `replay` for one-way feedback.
- A mechanism cannot be exported as an FMU as it is, because it imports numpy and MuJoCo.
- Per-link pose, acceleration and reaction forces can probably be recomputed from the saved MuJoCo state, without a new simulation.

### Gaps
- No export of a time-varying load table was found, on either side. Not every solver schema was read in full.

## 4. Which SolidCraft connections exist, and what pattern do they give?

### Takeaway
The antenna study is a complete round trip and the pattern to copy. Flow, heat, vibration and acoustic studies exist as SolidCraft commands, but nothing sends machine loads to them or returns results to a run.

### Cited Findings
- `mechanical.py` runs one headless command, keeps a JSON-RPC session, and exports STEP, STL, OBJ, 3MF, GLB, URDF, SDF, MJCF and an analysis snapshot — [Source](M/gui/mechanical.py:275-285,354-379,465-548)
- `rffield.py` steps: build the CAD, materials and ports — [Source](M/gui/rffield.py:157-187); start, rebuild if stale, poll every 0.5 s, keep the run in the design — [Source](M/gui/rffield.py:268-293); read the result — [Source](M/gui/rffield.py:313-329)
- One study at a time, with cancel and progress — [Source](M/gui/rffield.py:219-265)
- Loss heat is scaled to the real power, and can be passed on to a buoyant air study with `light_heat` — [Source](M/gui/rffield.py:479-517)
- Caching = the run kept in the design plus a stale flag; previews by file time. No cache keyed on loads — [Source](M/gui/mechanical.py:318-352)
- The guide says flow results do not go back into a Lab run, and that a project does not name its design — [Source](/media/riko/model_store/GIT_/embeddyn/docs/guides/mechanical-multiphysics.md, "What is not connected yet")
- Commands that can take emulator loads today — [Source](SC/crates/engine/src/cmd/multiphysics.rs):

| Command | Load it takes |
|---|---|
| `model.material` | constant `power_w` per body |
| `model.heat_source` | constant `power_w` on a face |
| `model.thermal_face` | temperature, flux or convection |
| `model.fan` | fan curve (m3/s, Pa), one fan per study |
| `vibration.force` | point, direction, amplitude in N, swept in frequency |

- Limits: heat does not work with cut cells or with inlets on inner faces — [Source](SC/docs/multiphysics-workspace.md:544-621)
- Rotating parts use a steady moving-frame model; blade passing is not resolved — [Source](SC/docs/multiphysics-workspace.md:737-763)
- Flow can run on a graphics card, on a finer lattice (`gpu_refine`, 1 to 16) — [Source](SC/crates/engine/src/cmd/multiphysics.rs, command `multiphysics.model.set`)
- **The X-ray anode study takes a list of exposures (voltage, current, time, pause)** and gives focal-spot, track and housing temperatures — [Source](SC/docs/multiphysics-workspace.md:962-994)
- Vibration gives resonances and frequency response — [Source](SC/docs/multiphysics-workspace.md:1021-1047). Acoustics is linear sound with rigid walls, at most 64^3 cells — [Source](SC/docs/multiphysics-workspace.md:808-836)
- Structural mode study: at most 150 000 free nodes. Grid with solids: at most 2 097 152 cells — [Source](SC/companion/cfd-solvers-rs/CASE_FORMAT.md:9-32)

### Inferences
- The Lab guide is out of date: it says flow is limited to 32 768 cells and that there is no solver for modes. The SolidCraft documents and commands say otherwise.
- The shortest first link is CT to X-ray anode: scan voltage, current and times already have the solver's form.
- A generic link would be: a mapping file (signal, statistic, body or face, quantity), a cache key of geometry + loads + settings hash, and a result written as plant parameters.

### Gaps
- No command for low-frequency magnetics, eddy currents, or static or transient stress of a CAD model was seen in the command list. The list was read, not run.
- Solver accuracy and run time were not tested.

## 5. What exactly is missing for each kind of physics?

### Takeaway
The main shortfalls are not in motion data. They are materials, a signal-to-geometry mapping, waveforms, and air or coolant flow.

### Cited Findings
- **Flow and heat:** fan signals unwired, film coefficients are fixed numbers — [Source](M/gui/machinetools.py:162-167), [Source](M/gui/partkinds.py:68-138); accelerated printer heat — [Source](M/gui/machinetools.py:147-150)
- **Electromagnetic:** averaged bridge duty — [Source](M/plants.py:285-308); step pulses reduced to counts — [Source](M/peripherals/MachineTools.cs:68-116); cables without current — [Source](M/leads.py:376-378)
- **Structural:** rigid links without material — [Source](M/mechanism.py:130-140); no reaction forces or accelerations among the outputs — [Source](M/mechanism.py:229-236)

### Inferences
Missing per physics:
- **CFD:** fan curve, duty or speed, vents and enclosure as fluid volume, chamber air, laser exhaust and air assist, tube coolant, heat per real body.
- **Thermal:** materials, contact resistances, real heat capacities, loss per motor, driver and supply, filament heat.
- **EM:** phase currents, switching edges (rise time, frequency), winding, core and magnet geometry, cable current spectrum and return path, tube high-voltage waveform.
- **Structural and vibration:** E, density, damping, yield limits; bearing and belt forces; accelerations; supports; excitation above 500 Hz.
- **All:** pose per link at a chosen time, signal-to-face mapping, time-table loads, field results, import of a reduced model.

### Gaps
- Which gaps matter most depends on the accuracy wanted. No target was given.

## 6. Machine x physics question x available signal x signal to add

### Takeaway
Six cases need little new data: CT anode heat, printer hotend cooling, printer frame vibration, arm motor heat, humanoid link loads and cat link loads. EM cases need waveform sources first.

### Cited Findings
- Sources of the "available" column are in section 1; solver commands are in section 4 — [Source](M/gui/machines.py), [Source](M/gui/machinetools.py), [Source](SC/crates/engine/src/cmd/multiphysics.rs)

### Inferences
The last two columns are judgements from the findings above. "Solver" names what was seen in SolidCraft.

| Machine | Physics question | Available | To be added | Solver |
|---|---|---|---|---|
| Printer | Hotend and part cooling | heater pin, `hotend_temp`, fan pins | fan duty, fan curve, real heat capacity, materials, melt heat | flow with heat |
| Printer | Chamber air and bed warp | `bed_heater`, `plate_temp` | chamber volume, vents, bed material | flow with heat; warp: none seen |
| Printer | Frame ringing | axis position and speed | acceleration, belt force (`load`), frame material, supports | vibration |
| Printer | Stepper and driver emission | belt position | step times, phase currents, chopper edges, cable current | antenna study (high frequency only) |
| Laser | Cut zone heat | light power, head position and speed, burn depth | beam profile, material data, heat spread, moving source | no moving source seen |
| Laser | Exhaust and air assist | lid angle, light on/off | fan and pump signals, smoke source, enclosure volume | flow, dust |
| Laser | Tube cooling | duty, 40 W light | electrical input power, water flow and temperature | flow with heat |
| Laser | Gantry vibration | positions, speeds | acceleration, `load`, materials | vibration |
| Laser | Tube supply emission | duty | high-voltage waveform, supply geometry | antenna study (high frequency only) |
| CT | Anode and focal-spot heat | `tube_power`, `beam`, 120 kV, 250 mA, times | voltage and current as signals, spot size, anode layers, rotor speed | X-ray anode heat |
| CT | Gantry air and oil cooling | housing and cooler temperature, ring speed, pump share | gantry CAD, fan curves, oil circuit | flow with heat, moving frame |
| CT | Ring stress and vibration | `ring_speed`, `ring_load`, masses | ring CAD, material, bearing forces, imbalance | vibration; static stress: none seen |
| Humanoid | Joint motor heat | total loss, joint load, angle | loss per joint, joint speed, motor and housing CAD | flow with heat |
| Humanoid | Link stress in walking | joint loads, foot force, pose | reaction forces, contact point and friction, CAD, material | static stress: none seen |
| Arm | Motor and joint heat | current, power, temperature per joint | motor CAD, winding and contact data | flow with heat |
| Arm | Link deflection and modes | angle, speed, torque | reaction forces, link CAD, material, gear stiffness | vibration |
| Arm | Bridge and cable emission | average current | PWM edges, supply ripple, cables | antenna study (high frequency only) |
| Cat | Servo heat | joint load, angle, total loss | current per servo (`RCServo` exists), servo CAD | flow with heat |
| Cat | Leg stress and foot impact | joint load, foot force | finer sampling, reaction forces, leg CAD, material | vibration; static stress: none seen |
| Cat | Cable heat and emission | cable path, bend, life | current per cable, servo pulse edges | antenna study (high frequency only) |

### Gaps
- The table was not tested with any solver run.
