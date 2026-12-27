# SolidCraft: what it can simulate and how another program can drive it

Source: local checkout `/media/riko/model_store/GIT_/embeddyn/externals/solidcraft`, read 2026-12-25, commit 3790a8943. Paths below are relative to it. Abbreviations: `S/` = `companion/cfd-solvers-rs/`, `M/` = `crates/multiphysics/src/`, `H` = `apps/multiphysics-host/src/process.rs`. "Measured" = run by this researcher on this machine (12 threads); everything else is read, not run. No GPU speed was measured here.

## Which solvers exist, and which work on real CAD geometry?

### Takeaway
`cfd-solve` 0.19.0 is one JSON-in, files-out batch program with 53 case types. Only five take CAD triangle bodies: airflow with heat (on the processor or a GPU, with dust and ion-wind add-ons), 3-D antenna FDTD, 3-D acoustics, structural modes and ray tracing. Almost everything else is a 1-D/2-D or plain-box solver. There is no CAD-geometry solver for static stress, magnetostatics, eddy currents, Joule heat or motors.

### Cited Findings

**CAD-capable case types** (closed triangle surfaces, `SurfaceBody`, at most 200,000 triangles each list, S/src/case/bodies.rs:13)

| Case type | Method, grid | Limits | Time | Precision, parallelism | Evidence |
|---|---|---|---|---|---|
| `collocated_flow3d`, processor | 3-D incompressible finite volume, SIMPLE/PISO/PIMPLE, uniform or graded box grid; bodies as staircase or cut cells. Laminar or LES (Smagorinsky/WALE) | 2^21 (2.1 M) cells with solids, 128 solids (S/src/case/obstacles.rs:120,128); 4097 nodes/axis (S/src/case/poly.rs:22) | transient or SIMPLE steady | f64; loops threaded only with cargo feature `parallel` and at least 512 items/thread (S/src/core/runtime.rs:119-147) | lid cavity Re 100 within 5.1 %; heated cavity Nu within 1.6 % at Ra 1e3-1e5 (example_cases/benchmarks/results.md, solver 0.18.0) |
| same with `gpu` member | D3Q19 lattice Boltzmann, Smagorinsky LES, cubes `refine` 1-16 times finer than the case grid (S/src/case/lattice.rs:1-4; S/src/case/poly.rs `GpuLattice`) | 2^30 lattice cells (S/src/case/lattice.rs:43); 7 inlets, 16 fans, 31 porous blocks, 3 rotating regions (:330,:520,:562,:585) | transient | f32, Vulkan/wgpu, several cards in one machine (S/src/gpu/split.rs) | channel parabola 3 %, pressure fall 6 %, "no other physical validation" (S/CHANGELOG.md:256-259) |
| `thermal` member of the above (conjugate heat) | implicit energy equation on the case grid, fluid and solids; per-axis conductivity, contact resistance, heat pipe, TEC, fan curves, porous blocks | grid limits above | **steady after the flow by default; transient only with `buoyancy`** (see next section) | f64, on the processor even for GPU flow | order-2 manufactured solution, layered conduction, energy balance (S/docs/VERIFICATION.md) |
| `antenna_fdtd3d` | 3-D Yee FDTD, graded grid, CPML, sheets/wires, conformal metal, lumped RLC, ports | 4 M cells, 400,000 steps, 1e11 cell-steps, 8 ports, 32 probes (S/src/case/antenna3d.rs:36-44) | transient pulse, results in frequency domain | f32 fields, rayon threads always (:500,:566-570); no GPU | dipole, patch, microstrip, round can tests (S/tests/antenna3d.rs) |
| `acoustic_fdtd3d` | 3-D linear acoustics, cubic cells | 262,144 cells, 6e9 cell-steps, 8 sources, 32 microphones (S/src/case/acoustic3d.rs:27-33) | transient | no threading or GPU found in the file | free-field law, box mode (S/tests/acoustic3d.rs) |
| `structural_modal3d` | 3-D hexahedral FEM, natural modes plus frequency response; linear, isotropic, touching parts bonded | 4 M grid cells but 150,000 free nodes, 64 bodies, 50 modes (S/src/case/modal3d.rs:21-31) | eigenvalue and harmonic only: no static, thermal or transient stress | direct sparse Cholesky, no threading found | cantilever, free bar, tip deflection (S/tests/modal3d.rs) |
| `optics_raytrace3d` | Monte Carlo rays, detectors, cameras | 4 M rays, 64 sources (S/src/case/raytrace3d.rs:42-48) | steady | threads with `parallel` (:1135) | tests present |

**CT physics: parametric, not CAD**
- `xray_anode_heat`: axisymmetric anode disc (radius x depth), layered metals, radiation, one-temperature housing; at most 32 exposures and 2000 phases; constant properties; analytic flash rise under the spot — S/src/case/anode_heat.rs:1-41, 220-225. Tests compare with half-space, radiation and textbook flash formulas — S/tests/anode_heat.rs.
- `xray_tube_steering`: coils and cores by elliptic integrals, relativistic electron paths; 8 coils, 201 sweep values, 5000 electrons. It is a current sweep, not time stepping, and **leaves out eddy currents, a closing yoke and space charge** — S/src/case/tube_steering.rs:1-30, 836.
- `xray_scintillator`: Monte Carlo photons and light in one crystal array, up to 20 M photons — S/src/case/scintillator.rs:31-33. No CT image reconstruction or patient scan case type appears in the case list (S/src/case.rs:221-392).

**Box, 2-D or 1-D (teaching or template size)**
- `maxwell3d`: Yee FDTD in an **empty uniform box** with metal or magnetic walls and one Gaussian or point pulse; no bodies, no absorbing boundary; at most 20,000 steps, 16 probes; f64 on processor, f32 on GPU — S/src/case/domains/electrical.rs:872-920, 1063-1068; S/src/gpu/maxwell.rs:1-3.
- `edge_cavity3d` Nedelec FEM: at most 512 boxes — electrical.rs:1180. TE101 frequency off 0.29 %, 170 s run — benchmarks/results.md.
- `rans_transport3d`: SA, k-epsilon, SST/DES, Reynolds stress equations on a box with a **prescribed velocity and velocity gradient**; not coupled to the flow solver — S/src/case/poly.rs:1280-1290. `collocated_flow3d` has only LES models — S/src/fvm/models.rs:173-178.
- `joule_heating2d`: rectangle, constant voltage and conductivity, transient heat, 20,000 steps — S/src/case/domains/physics.rs:567-592.
- `solid_heat3d`: box, transient, one uniform constant source and one material — S/src/case/poly.rs `SolidHeatCase`.
- `elasticity2d` (rectangle), `bar_modes1d`, `j2_uniaxial`, `phase_field_fracture1d`, `cosserat_cantilever` — S/docs/DOMAIN_CASES.md.
- `multiphase_box` (Euler-Euler or VOF) and `spray_injection`: at most 32,768 cells — physics.rs:1383,1604. `dem_granular`: 4000 spheres in a box — S/src/case/domains/mechanics.rs:651. `lbm_d2q9`: 2-D. `dg_advection1d`: 1-D. `euler1d`: compressible flow in 1-D only.
- `spice_circuit`: 64 KiB netlist, 20,000 transient steps, 32 probes — electrical.rs:24,104,162; PWL and PULSE sources — S/src/circuit/parser.rs:996,1029. `battery_cell`: SPM/SPMe/DFN, up to 64 current segments, 64 cells in series — electrical.rs:402-447. `pdn_ir_drop`: 16,384 nodes, DC — :1328.
- The solver's own document says none of the 0.7.0 domain cases uses CAD geometry — S/docs/DOMAIN_CASES.md "Limits".

**In the Rust library but with no JSON case type**
- 2-D magnetostatics with nonlinear B-H, coils and Maxwell stress — S/src/fem/solid_em.rs:1-5,253.
- 2-D **time-harmonic** eddy currents, boundary A = 0 — S/src/fem/flow.rs:627-660. No time-domain or 3-D eddy-current solver was found by searching `src` for eddy/magneto.
- PEEC conductor R, L, C with SPICE export — S/src/rf/peec.rs:1-5; rigid multibody — S/src/multibody/rigid.rs; partitioned fixed-point coupling with Aitken relaxation — S/src/multiphysics/coupling.rs:37.

**Provenance and licence**
- MIT. Rust port of `xsession/cfd_solvers` at revision 7cceaaad; `unsafe` forbidden; dependencies vendored — S/Cargo.toml, S/LICENSE. 252 of 285 upstream units ported, 33 partial; upstream CUDA, SYCL and MPI not ported — S/parity/status.json. No explicit SIMD code found.
- Verification is mostly parity with upstream C++ (682 scenarios) and analytic checks. The document itself disclaims mesh convergence across methods, physical experiment validation and GPU qualification — S/docs/VERIFICATION.md.

**Speed**
- Measured: `patch-antenna`, 109,650 cells x 6673 steps in 3.48 s at about 8.5 threads = **about 210 million cell-steps/s**.
- Measured: `flow-electronics-enclosure-cht`, 1629 fluid cells x 300 steps in 5.04 s on one thread = **about 0.1 million cell-steps/s**, including pressure solves, fan loop and heat refreshes. Too small a grid to extrapolate.
- Project's claims, not checked: Tesla V100, 630 M cell-updates/s for LBM on 1.8 M cells; 6400 M cell-steps/s for `maxwell3d` GPU against 48 M on the processor — S/CHANGELOG.md:184-194,256.

**Disagreements between docs and code**
- The binary present, S/target/release/cfd-solve, has **no GPU solver**: `cards` returns `[]` and it contains the "build cfd-solve with `--features gpu`" refusal, although the machine has a Tesla V100 32 GB and a GTX 1050 Ti (measured).
- scripts/run-multiphysics.sh builds without `gpu` or `parallel`; S/build.sh uses `--all-features`.
- Application preflight still warns that "CAD-to-volume meshing and arbitrary CAD study execution are unavailable" (M/lib.rs:581), yet `multiphysics.model.*` builds cases from CAD bodies (M/model.rs:1482).
- S/src/case/conjugate.rs:7 says "no buoyancy", but the same file implements it (:105).
- Antenna runs report backend `native_rust_serial_cpu` although they use many threads (measured).

### Inferences
- For CT gantry or printer cooling, the GPU lattice flow plus conjugate heat is the strongest asset. For cable and board radiation it is `antenna_fdtd3d`.
- Conjugate heat uses molecular fluid conductivity: no eddy diffusivity was found in conjugate.rs or partial.rs. Under-resolved turbulent cooling would therefore probably be underpredicted.
- Motors, solenoids, gradient-type coils and thermal stress on real parts need another solver.

### Gaps
- GPU speed on this machine, and whether the GPU tests pass here: needs a rebuild. The GPU tests pass silently when no card is found (S/tests/gpu_lattice.rs:1-4), so a green run alone proves nothing.
- The test suite was not run.

## Which accept time-varying input, restart or initial fields, and what must be added for co-simulation?

### Takeaway
No case type offers restart, input during a run, or a general power(t), boundary(t) or motion(t). `cfd-solve` is strictly one batch run per case. The flow library already has most of the setters needed, so a stepping interface is a moderate addition, not a rewrite.

### Cited Findings
- Commands are only `list`, `cards`, `run`, `example`, `coverage`, `verify`, `suite` (measured `--help`). A finished output folder cannot be reused — S/src/case.rs:560-564.
- **Flow start** is one uniform velocity and pressure (`initial_velocity`, `initial_pressure`) — S/src/case/poly.rs `CollocatedFlowCase`. Inlets, fans, `power_w` and `rpm` are constants.
- **Transient heat**: the energy equation is stepped with `dt` only if `thermal.buoyancy` is present — S/src/case/poly.rs (run loop, `state.step`), S/src/case/conjugate.rs:1036-1043. Otherwise one steady solve is made. Expansion must be above 0, but gravity may be zero (conjugate.rs, `EnergyState::new`).
- A solid without both density and specific heat gets the fluid's heat capacity, and the report flags its history as not physical — conjugate.rs:700-712,1206.
- **Motion**: `motion: turning` moves bodies through the grid at one constant rpm; no translation; refused together with heat — S/src/case/rotating.rs:22-48; S/src/case/turning.rs:16-18 and its check. Otherwise a rotating frame (MRF) is used.
- **What does vary in time**: anode exposures, kV, mA, seconds, pause (anode_heat.rs `Exposure`); battery current segments; SPICE PWL/PULSE; fixed antenna and acoustic signal shapes.
- **Space-varying boundary** profiles exist (`transferred`, one value per face) but are constant in time — S/README.md 0.10.0.
- **Checkpoints**: read/write functions exist in S/src/io/formats.rs:54-190 but no case calls them; the HDF5 FVM variant is a stub seam (:213-246).
- **Setters already in the flow solver**: `set_velocity_boundary_value`, `set_face_profiles`, `set_body_acceleration`, `set_implicit_drag`, `initialize_fields`, `step_piso` — S/src/fvm/collocated.rs:311,348,405,416,378,1166. `EnergyState::step(flux, inflow_k, dt)` is public — conjugate.rs:1037.
- **Live output**: `progress.json` at most four times a second, with step, simulated time and goal values — S/src/case/poly.rs `Progress`. Goals can be point, body or global temperatures and pressures, at most 32 — S/src/case/goals.rs:18. `flow_motion.json` keeps up to 400 frames — S/src/case/motion.rs:13.

### Inferences
Minimum additions, in order of value:
1. `schedules` in the case: piecewise-linear tables for `power_w`, inlet velocity/temperature, fan curve scale and rpm. Enough for one-way coupling from a recorded firmware trace.
2. Transient heat without buoyancy, optionally on a frozen flow field, with larger thermal steps. Today's workaround is buoyancy with zero gravity.
3. Save and load of velocity, pressure, face flux, temperature, fan and turning state.
4. A `serve` mode: `step(dt, inputs) -> goals` over stdin/stdout or a socket. GPU flow also needs its distribution functions kept or saved.
5. A moving or masked heat source (laser spot, hotend) and prescribed translation.

A workable approach without solver changes: run CFD sweeps offline, fit thermal resistances and time constants, and run that reduced model beside the firmware. Firmware steps are far shorter than flow steps, so direct lock-step coupling looks impractical in either case.

### Gaps
- Numerical behaviour of the zero-gravity workaround was not tested.

## What is companion/cfd-grid?

### Takeaway
A gRPC job scheduler, not a distributed solver. It has the same commands as `cfd-solve`, so it can replace it unchanged.

### Cited Findings
- One run never spans machines. Several cards in one machine share one airflow run from 16 M lattice cells — companion/cfd-grid/README.md; src/lib.rs `SHARED_CELLS`.
- RPCs are `Status` and `Run(case_json, slot, share)`, streaming progress and then files; dropping the stream stops the run; no inputs during a run — proto/grid.proto.
- Case limit 64 MiB (src/lib.rs `MAX_CASE_BYTES`). Shared token, **no encryption**; private network only — README.md "Safety".
- Use: `cfd-grid serve` on each machine, `CFD_GRID_SERVERS=...`, then `SOLIDCRAFT_CFD_SOLVE=/path/to/cfd-grid`. MIT.

### Inferences
- Good for parameter sweeps that build reduced models; no help for lock-step co-simulation.

### Gaps
- No `target` folder exists, so it is not built here. Its speed claims were not checked.

## How do CAD bodies become cases, and what limits does the application enforce?

### Takeaway
SolidCraft tessellates bodies, builds the JSON case and runs the solver as a child process. Its limits (32,768 grid cells, 16 MiB of results) are far below the solver's. For serious runs, export the case and call `cfd-solve` directly.

### Cited Findings
- A `Study` holds the case, runs and an optional CAD link; model studies name bodies and persistent faces — M/lib.rs (`Study`), M/model.rs:1-13. A changed model must be rebuilt before a run — crates/engine/src/cmd/multiphysics.rs (`start`).
- Model study inputs: bodies, face openings, fan curves, internal fans, rotating and porous bodies, material and constant power per body, face heat, buoyancy, `gpu_refine` 1-16, viscosity, density, end time — M/model.rs:40-130,186-345,519-660. Absorbed heat from an optical or antenna run can feed a heat study (`LightHeat`, :317).
- Default body conductivity is a 1 W/(m K) starter value, not the CAD material — M/model.rs:374 and `ModelHeat` comment.

| Limit | Value | Where |
|---|---|---|
| Case grid cells (acoustics 262,144) | 32,768 | M/lib.rs:75,552 |
| Steps; cells x steps | 20,000; 50 M | M/lib.rs:76-77,556 |
| Case JSON | 2 MiB | M/lib.rs:66 |
| All results; one file | 16 MiB; 8 MiB | H `MAX_ARTIFACT_BYTES`, `read_evidence` |
| Files; bodies per model study | 128; 256 | H; M/model.rs:33 |
| Live jobs; run time | 2; 2 h (`SOLIDCRAFT_CFD_TIMEOUT_S`, up to a week) | crates/engine/src/multiphysics_jobs.rs:9; H |

- With a card, a 32,768-cell grid still allows up to 2^30 lattice cells, because `refine` multiplies it — M/model.rs:2055-2085.
- **Process protocol**: private temp folder, `cfd-solve run case.json --out results`, poll `progress.json` every 250 ms, exit status, then `manifest.json` — H `run_inner`. The manifest must have schema `cfd-solvers-rs/run/1`, the pinned revision, a known version, the expected backend word and the needed capabilities — M/lib.rs:694-754.
- **Results**: VTU/PVD fields, VTI (antenna, modes), CSV, JSON reports, Touchstone S-parameters (measured output folders; S/src/case).
- **crates/dynamics** is a separate rigid multibody solver: joints, motors, springs, end stops, RK4 or Dormand-Prince; 200 bodies, 400 joints, 2 M steps — crates/dynamics/src/lib.rs, model.rs:13-23. Drives **do** take time tables (`Profile`, constant, ramp, harmonic, points; model.rs:187-215). Commands `motion.simulate` and `motion.load_case` give part loads as JSON or CSV — docs/motion-load-case.md.
- **crates/gpu** is the picture renderer and path tracer, not a physics back end (its files are `path/` and `wavefront/`).

### Inferences
- `motion.simulate` is the most direct route today for a firmware trace: record stepper or servo positions, pass them as point tables, read joint loads. It is a batch run too.
- A 16 MiB cap leaves room for few full frames; goals and CSV are the practical results inside the application.

### Gaps
- `motion.simulate` point tables are capped at 10,000 points (`MAX_PROFILE_POINTS`, crates/dynamics/src/model.rs:181), so long firmware traces must be decimated or split. How to continue a split run was not checked.

## Which interfaces can drive it, and can it run an external solver?

### Takeaway
Two good routes: call `cfd-solve` directly with JSON, or drive headless `solidcraft-cli mcp` (also from Python) for CAD and study building. Plugins cannot start programs, but the solver path is replaceable.

### Cited Findings
- **Direct**: any program can write the case and run `cfd-solve run`. Unknown fields are refused, so typos fail loudly — S/src/case.rs:220.
- **CLI**: `solidcraft-cli run script.json`, `eval`, `export-snapshot`, `mcp` (measured `--help`); the CLI sets the solver host — apps/solidcraft-cli/src/lib.rs:786.
- **MCP**: headless, bridged to the running app, or loopback HTTP with a bearer token — docs/mcp.md. Requests are served one after another.
- **Control channel**: loopback JSON lines with a token; `engine.execute`, `engine.batch`, `engine.script` — crates/control/src/server.rs:1-5; crates/ui-egui/src/control.rs:1-10.
- **Commands**: `multiphysics.model.create/set/condition/heat/material/heat_source/goal/build`, `study.update/sweep`, `run.start/status/cancel/keep`, `case.export`, `result.query/inspect/report/export`, plus antenna, acoustics, vibration, optics, xray_anode, xray_tube, scintillator and corrosion groups — crates/engine/src/cmd/multiphysics*.rs.
- **Python**: `sc.session()`, `headless()`, `connect()`, `Session.call(command, **params)` — python/src/solidcraft/_session.py:68,185-201. **TypeScript**: typed `Session` over the same MCP server — typescript/README.md. Neither has special multiphysics helpers (no match for "multiphysics" in either `src`).
- S/src/python.rs is **not** a Python binding: version string and an XDMF writer in plain Rust, no C interface.
- **Plugins**: sandboxed WebAssembly with commands, files and storage, and no network or process interface — docs/plugins.md:9; crates/craft-plugin/wit/plugin.wit.
- **Solver replacement**: `SOLIDCRAFT_CFD_SOLVE` names the executable, else `cfd-solve` on PATH — H `configured_host`. In Rust, the `Host` and `Job` traits can be implemented — crates/engine/src/multiphysics_jobs.rs:22-36.

### Inferences
- An OpenFOAM or Elmer wrapper behind `SOLIDCRAFT_CFD_SOLVE` is possible only if it accepts existing case types and writes the exact manifest identity, which would misstate which solver ran. A new `Host` with its own manifest identity, or an external program that reads the exported geometry, is cleaner.

### Gaps
- `/media/riko/model_store/models2/solidcraft/target/release/solidcraft-cli`, the configured MCP server path for this session, does not exist; a built one is in this checkout's `target/release`.

## What geometry can external solvers get, and is there a volume mesher?

### Takeaway
Exports are good: named faces survive in JSON, STEP and ASCII STL. No tetrahedral or CutFEM volume mesher was found, so external FEM needs Netgen, Gmsh or similar.

### Cited Findings
- **Exchange snapshot** (`export-snapshot`, or crate `solidcraft-exchange`): welded mesh per body with named, typed faces, edges and corners, parameters, materials, feature history; parameter overrides; same bytes for the same input — docs/formats/exchange-snapshot.md.
- Snapshot materials carry density, elasticity, strengths, conductivity, expansion and specific heat. **No electrical conductivity or permeability** — crates/exchange/src/schema/material.rs:35-67.
- **STEP with face names** (`file.export_step`, `face_names`); the document reports Netgen 6.2.2607 keeps them in flat exports only — docs/formats/step-face-names.md.
- **ASCII STL, one solid per face**, for snappyHexMesh and cfMesh — docs/formats/stl-face-solids.md.
- Also mesh and scene formats such as OBJ, 3MF, GLB and USD — solidcraft-cli `--help`; crates/io/src/formats.rs:373-393.
- Searches for tetrahedral, tet4, Delaunay and CutFEM in solidcore, cadmpeg and exchange found only surface-repair tests and volume integrals, no volume mesher. `cadmpeg` reads and writes CAD and scene files (crates/cadmpeg/src).
- The companion's own volume meshing is grid based: staircase voxels, cut cells measured on up to 8 sub-cells per axis (S/src/case/cut_cells.rs:25), partial cells for heat. Its library has Tet4 elements (S/src/em/edge.rs) and an OpenFOAM polyMesh reader (S/src/io/formats.rs:536), but no case uses the reader.
- On the processor, cut cells are refused with heat, rotating regions, internal fans and porous blocks — S/src/case/poly.rs (`run_flow`).

### Inferences
- The snapshot is the best contract: persistent face names can carry boundary conditions to any solver. Electrical properties need a side table.

### Gaps
- No export was run, so names in real files were not checked.

## What is already there for the CT machine?

### Takeaway
51 ready case files. Cases 01-03 use a real CT gantry CAD model and need the GPU build; the rest are simplified loads, and the README calls them a stress test, not design calculations.

### Cited Findings
- "None is validated against a measured scanner" — S/examples/ct-scanner/README.md.

| Case | Content (read from the files) |
|---|---|
| 01 cooling | 40 x 21 x 35 graded grid, refine 3, 6 bodies (Housing 8692 triangles, Disc, Tube 300 W, Detector 600 W, Generator 500 W, DAS 300 W), 3 roof fans, 2 porous coolers, rotor ring 0.445-0.9 m at 120 rpm, 755 steps; no buoyancy, so **steady heat** |
| 02 rotor turning | 40 x 18 x 40, refine 4 (1.84 M lattice cells), 180 rpm, parts really move, playback frames, **no heat** |
| 03 dust | refine 3, cut cells, dust, steady heat, rotor standing |
| 04 inverter pulse | `maxwell3d` 300^3 = 27 M cells, 4 mm, 4000 steps, **empty metal box**, one point pulse; no gantry geometry |
| 10 HV inverter | SPICE series-resonant stage, 540 V pulse, 20,000 steps of 100 ns |
| 19 focal track | `solid_heat3d` box with uniform constant source; the separate example `xray-anode-heat.json` is the better model |
| 20 tube oil | density 1.2 and conductivity 0.1: density is that of air, not oil |
| 24 detector arm | 2-D rectangle, 340 m/s^2 |

- Separate CT examples: S/examples/xray-anode-heat.json, xray-tube-steering.json, ct-scintillator.json.
- Scripts that build and study a CT gantry are in docs/multiphysics-site/tools/ (`ct_gantry_example.py`, `ct_gantry_detailed.py`, `ct_gantry_demo.py`, `ct_gantry_maps.py`, `ct_gantry_animation.py`): worked examples of driving SolidCraft from another program.
- Run all: `cfd-solve suite examples/ct-scanner --out OUT`; the report gives time and peak memory per case — S/src/bin/cfd-solve.rs:92-110.

### Inferences
Coupling points from an emulated CT, easiest first:
1. kV, mA and exposure timing to `xray_anode_heat` exposures: works today, one run per protocol.
2. Generator gate timing to a SPICE PWL/PULSE netlist: works today.
3. Gantry angle and speed to `motion.simulate` drives: works today for loads.
4. Fan speed, rotor rpm and component power to gantry cooling: works today for steady points; transients need the additions above.
5. Magnet current to tube steering: works as static points; eddy delay is missing.

### Gaps
- Which of the gantry scripts produced cases 01-03 was not established.
- None of the 51 cases was run.
