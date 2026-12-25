# Embeddyn Unified Feature Set

Embeddyn combines all implemented Phase 1-6 capabilities into one engineering platform.

## Core modeling and reproducibility
- versioned simulator-independent project model
- unit-aware parameters and typed signals/events/buses
- declarative coupling transforms
- component definitions and instances
- parameter ownership, overrides, and provenance
- immutable compiled run plans, lock files, and manifests

## Storage and telemetry
- SQLite local metadata registry with migrations
- SHA-256 content-addressed artifact store
- Parquet/Arrow-oriented telemetry with streaming fallback
- event, bus, checkpoint, and run artifact registration

## Co-simulation runtime
- deterministic fixed-step and multi-rate scheduling
- iterative convergence coupling
- checkpoint/resume and replay
- isolated adapter workers
- real-time pacing, deadline monitoring, and HIL-oriented safety hooks

## RF / EMC engineering
- dedicated Local Studio RF / EMC perspective
- built-in Touchstone S-parameter parser and S11/return-loss/VSWR/impedance analysis
- antenna resonance and return-loss bandwidth detection
- analytical rectangular microstrip patch seed from target frequency, dielectric constant and substrate thickness
- generated standalone openEMS full-wave patch model with S1P, impedance summary and principal-plane far-field export
- first-order resonant-path scaling and series-reactance tuning hints, with a Studio action to apply the S11 length correction
- FFT of CSV or live simulation telemetry for switching-harmonic/RF-noise inspection
- dBV/dBuV/dBm spectral metrics with configurable reference impedance
- sample-rate/Nyquist/timing-jitter diagnostics and custom engineering limit masks
- optional scikit-rf network analysis dependency
- 3-D field studies of RF layouts, patch antennas and noise sources in CAD designs with SolidCraft: S-parameters beside the circuit model, gain, efficiency, emission against FCC limits, heat; the field drawn in 3-D, in the board, on a cut plane, as a surface of equal strength or as a radiation lobe
- RF layout editor: parts and copper by mouse, bends, footprints and own pads, a running check against the circuit, export to KiCad, Gerber, DXF, IPC-2581 and ODB++
- KiCad 9 and 10 plugin: places an RF layout on the board, and sends selected copper to a 3-D field study
- circuit envelope and Volterra analysis, a finite-element cross-section tool, antenna sizes from a frequency, checks against radio standards
- version-managed recursive openEMS source integration, CLI build helper, generated trusted model workflow, and safe native XML solver runner

## Engineering integrations
- Renode firmware emulation
- Webots mechanical simulation bridge
- ngspice and LTspice electrical simulation adapters
- KiCad extraction, SPICE inspection, and plugin integration path
- reusable multi-fidelity mechatronic component catalog
- the 1000 most popular microcontrollers, sensors, displays and actuators, ranked, with the state of each in embeddyn; Renode models, board part kinds and tests for the parts added from it
- sensor chips as a Renode model and a CHSM driver checked against each other (`sensor new|try|add`); chip files started from a relative and checked (`target find|new|check`)
- STM32 debugging on real hardware: OpenOCD target and flash driver per part number (STM32H5 included), ST-LINK identification, cortex-debug launches

## Boards and the Lab
- boards of your own from KiCad, CubeMX, a photo or by hand, live in 2-D and 3-D; private libraries of a company's boards, parts and designs in git
- boards read from photos, or from Gerber, drill, pick-and-place, IPC-D-356 and assembly PDF files, into a netlist and an emulated board
- the exact 3-D board from a `.kicad_pcb` or Gerber files, with KiCad's 3-D models where installed, and its LEDs, buttons and displays live
- sound: a speaker that plays a pin or a board's speaker, a microphone that feeds an ADC pin
- one file and folder picker behind every path field of every workspace, and Browse buttons in the integrated tools
- control design (the Control workspace): PID with IMC tuning, LQR, LQI, pole placement and a Kalman estimator on a
  template, transfer function, state space, motor or actuator; margins, step and load tests; code in Rust, TypeScript or C
- motors: brushed DC, synchronous (PMSM), BLDC, induction, vibration (ERM, LRA) and ultrasonic models with presets;
  encoders (incremental, hall, absolute, sin/cos) into Renode and into the loop analysis, with decoder code
- designers: actuators from datasheet values (servos to induction motors), display modules, Renode emulations as
  parts; LVGL screens for a board's display, drawn and run in Renode
- workspaces: LEDs (effects on addressable chains), States (CHSM state machines live from the run), Harness with real
  connectors and the BOM, Mechanical (SolidCraft), UI (screens), Debug probe (OpenOCD Studio), FPGA loader
- large schematics: groups by block, bus or name, square wiring with trunks, system files built from blocks
- one Add component window with an editor for every kind of part: circuits, masses, mechanisms, heat, equations, boards, instruments, 3-D bodies
- whole machines from parts, with a machine tree and metrics by subsystem: humanoid, robot cat, CT twin, 3-D printer, laser cutter
- cables over moving joints with their life, cables between boards, and both laid by hand on a 3-D bench
- cameras, ToF cameras, lidars and microphones on a machine; pictures recorded, streamed, or fed to emulated firmware
- a Performance tab: heat map, flame graph and timeline of the firmware, in Renode and on a real chip
- Lab settings in one page; a standalone Linux/Windows program and installer

## Distributed execution and HIL
- worker registry, heartbeat, and capability matching
- persistent job queue and cancellation
- parameter-sweep experiment expansion
- disarmed-by-default HIL safety gate
- output allowlists, clamping, slew limits, watchdogs, and emergency-stop handling

## Digital twin and engineering evidence
- measurement ingestion and state snapshots
- simulation-to-measurement alignment and metrics
- calibration fitting
- uncertainty and Monte Carlo sampling
- requirements traceability
- evidence report generation and artifact registration

The primary CLI is `embeddyn`; `vsd` is retained only as a compatibility alias during migration.
