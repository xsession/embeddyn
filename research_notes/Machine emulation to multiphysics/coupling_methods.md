# Coupling firmware-in-the-loop co-simulation with high-fidelity field solvers

State of knowledge: 2026-12-25. Evidence tags: **[read]** = source page or paper text was read; **[snippet]** = only a search-result summary or abstract was seen, so check before quoting; **[unverified]** = no usable source found. Items under "Inferences" are the researcher's own reasoning, not published results.

## 1. Which architecture: trace replay, maps, ROMs or live coupling?

### Takeaway
Use a layered design. Maps and reduced-order models (ROMs) run live inside the co-simulation; the field solvers run offline, fed by recorded and averaged load traces; live two-way field coupling is kept for short windows in which the field changes the firmware's behaviour within the solver's own time scale. No single published study demonstrates this whole chain with real firmware; the recommendation is assembled from evidence for its parts.

### Cited Findings
- A full heat-sink model of about 30,000 states took over 30-36 hours in Simulink; a 5-state linear parameter-varying (LPV) ROM scheduled on air mass flow ran the same case in under 5 seconds, with under 0.01% DC error for the mid-range model **[read]** — [MathWorks](https://www.mathworks.com/help/control/ug/create-lpv-model-and-compare-with-full-model.html)
- A controller FMU has been coupled live to OpenFOAM through preCICE (PID control of a cylinder in cross-flow, step 0.0001 s). The uncontrolled amplitude was 0.48 mm against a 0.6 mm reference, about 20% low, which the authors suggest may come from explicit coupling and an explicit solver **[read]** — [Willeke et al. 2023](https://ecp.ep.liu.se/index.php/modelica/article/download/958/866)
- FEM motor co-simulation with Simulink is reported to suffer from long computation times, large data storage and convergence problems (NTNU thesis) **[snippet]** — [NTNU 2021](https://ntnuopen.ntnu.no/ntnu-xmlui/bitstream/handle/11250/2784242/no.ntnu:inspera:79786156:47638451.pdf?sequence=1)
- A flux-linkage-based motor model with saturation, spatial harmonics, temperature and iron loss executed in 1 microsecond on a real-time target, with a 100 microsecond control period (10 kHz PWM); it is proposed as an alternative to field-circuit co-simulation **[read]** — [MDPI Machines 13(2) 164](https://www.mdpi.com/2075-1702/13/2/164)

### Inferences
Decision table (researcher's synthesis):

| Situation | Method | Reason |
|---|---|---|
| Field result does not alter firmware behaviour (stress, warpage, EMI margin, hot-spot check) | One-way trace replay | Cheapest, repeatable, solver-independent |
| Field responds effectively instantly and depends on few variables (motor torque and flux against current, angle, temperature; fan curve; heat-transfer coefficient against flow) | Precomputed map | Quasi-static; evaluated at the co-simulation step |
| Field has memory, near-linear, feeds a sensor the firmware reads (hotend, motor winding, heatsink, structural vibration) | ROM: LTI, LPV or modal | Closes the loop at co-simulation speed |
| Slow two-way effect (temperature changes resistance, magnet flux, flow) | Windowed exchange: run ROM, replay averaged trace in the solver, correct the ROM, repeat | Waveform relaxation at the level of whole runs |
| Strong two-way effect at the solver's own time scale, or ROM outside its validity range | Live two-way coupling over a short window | Only case that justifies the cost |

- Cost check: at 1000 times slower than real time, 10 minutes of machine time takes about 7 days of solving. Live coupling is therefore a matter of milliseconds to seconds of machine time, not minutes.
- A useful first test: replay the same trace with and without the feedback term in the ROM. If the firmware-visible outputs differ by less than the acceptance tolerance, one-way replay is enough.

### Gaps
- No published head-to-head comparison of the four options on one machine with real firmware was found.

## 2. Coupling tools and standards

### Takeaway
Use FMI 3.0 as the model boundary on the system side and preCICE as the field-solver boundary, with SSP describing the assembly. The existing preCICE-FMI runner is a useful bridge but is limited to scalars at one vertex.

### Cited Findings
**preCICE**
- Latest release is v3.5.0, 11 November; it adds conservative partition-of-unity RBF mappings through Kokkos and better timestamp comparison for long runs **[read; page omits year]** — [Releases](https://github.com/precice/precice/releases). The year 2026 comes from Wikipedia **[snippet]** — [Wikipedia](https://en.wikipedia.org/wiki/PreCICE_(software))
- v3.2 added sub-step time interpolation across all acceleration schemes, with implicit schemes exchanging sub-steps by default, plus experimental just-in-time mapping and runtime remeshing. v3.4 lets quasi-Newton acceleration respect physical bounds and extends 1D-2D, 2D-3D and 1D-3D multiscale mapping **[read]** — [Releases](https://github.com/precice/precice/releases)
- Licence LGPL-3.0 **[read]** — [GitHub](https://github.com/precice/precice)
- Bindings: C and Fortran in the main repository; Python (`pyprecice`), Matlab, Julia and Rust (`cargo add precice`) as separate projects **[read]** — [preCICE API docs](https://precice.org/docs/couple-your-code/api/)
- Official adapters: CalculiX, code_aster, deal.II, DuMuX, DUNE, FEniCS (legacy), FEniCSx, Nutils, OpenFOAM, SU2 (SU2 needs a maintainer). Third-party: Elmer FEM (seeking maintainers), MBDyn, OpenRadioss, LIGGGHTS, FEBio, Fluent (experimental), COMSOL (not maintained) and others. No dedicated electromagnetic solver is described among them **[read]** — [Adapters](https://precice.org/docs/adapters/overview/)
- Waveform iteration in preCICE allows different, even adaptive, step sizes per participant; quasi-Newton remained effective with a slight increase in iterations at step ratios up to 100:1 or 1000:1. Explicit coupling, extrapolation and interpolation over several windows are future work **[read]** — [Rodenberg and Uekermann 2025](https://arxiv.org/abs/2511.07616)
- In its fluid-structure test, synchronising every 10 steps instead of every step raised average iterations from 2.01 to 2.78 (+38%); at 100 steps per window they rose to 6.80. Cheap single-value linear interpolation was good only up to about 10 sub-steps per window **[read]** — [same paper](https://arxiv.org/abs/2511.07616)

**preCICE-FMI runner**
- Supports only co-simulation FMUs, FMI 1, 2 and 3; scalar variables only; exchange through a single vertex; runner 0.2 needs preCICE v3 **[read]** — [Runner docs](https://precice.org/docs/tooling/fmi-runner/)
- Written in Python on FMPy; supports explicit and implicit coupling with acceleration; implicit coupling stores and restores FMU state; runs serially; does not log internal FMU errors (as of the 2023 paper) **[read]** — [Willeke et al. 2023](https://ecp.ep.liu.se/index.php/modelica/article/download/958/866)
- Two published examples: a partitioned mass-spring oscillator (maximum error 3.48e-2, identical to the Python version to 1e-5) and the OpenFOAM cylinder with a PID controller FMU described in section 1 **[read]** — [same paper](https://ecp.ep.liu.se/index.php/modelica/article/download/958/866)

**FMI 3.0**
- Adds arrays, a binary type, clocks, terminals (semantic grouping of variables so compatible signals connect easily), Intermediate Update Mode for setting inputs during a step, and adjoint derivatives; full FMU state can be saved and restored **[read]** — [FMI specification](https://fmi-standard.org/docs/main/)
- Event Mode pauses simulated time to process events, so simultaneous events have a defined order. Clocks are time-based or triggered. In Scheduled Execution the importer acts as task scheduler with fixed priorities and pre-emption, aimed at real-time simulation of black-box models **[read]** — [Hansen et al. 2022](https://mdpi.com/2079-9292/11/21/3635)
- FMI-LS-BUS v1.0 (network communication) was released 2025-07-21; FMI-LS-STRUCT covers structured data **[read]** — [OpenModelica workshop 2026](https://openmodelica.org/images/M_images/OpenModelicaWorkshop_2026/Lennart_Arun_OMSimulator_talk_OM_2026.pdf)
- Rust: `fmi` imports FMI 2.0 and 3.0, `fmi-export` 0.3.0 exports FMI 3.0 FMUs, `fmi-sim` is work in progress **[snippet]** — [docs.rs fmi](https://docs.rs/crate/fmi/latest), [docs.rs fmi-export](https://docs.rs/crate/fmi-export/0.3.0)
- A SystemC virtual platform has been wrapped as an FMU and connected over TCP/IP **[snippet]** — [arXiv 2507.18339](https://arxiv.org/pdf/2507.18339v2)

**Others**
- SSP 2.0 supports FMI 3.0 and stays compatible with SSP 1.0 artefacts **[snippet]** — [Modelica Association](https://modelica.org/news/2025-01-08-ssp-20-released/)
- OMSimulator: FMI 3.0 co-simulation and model exchange, mixed FMI 2/3 models and import of SSP from other tools work; missing SSP concepts were still on the to-do list in February 2026 **[read]** — [OpenModelica workshop 2026](https://openmodelica.org/images/M_images/OpenModelicaWorkshop_2026/Lennart_Arun_OMSimulator_talk_OM_2026.pdf)
- HELICS: v3.7.1, 21 November 2026, adds back-pressure when a receiver falls behind **[read]** — [Releases](https://github.com/GMLC-TDC/HELICS/releases). BSD-3-Clause; APIs for Python, C, Java, Octave, Julia, Matlab, Simulink; mainly used in energy systems **[read]** — [GitHub](https://github.com/GMLC-TDC/HELICS)
- MUI 2.0: header-only C++ over MPI, wrappers for C, Fortran and Python **[snippet]** — [CoSeC 2026](https://www.cosec.ac.uk/wp-content/uploads/2026/03/CoSeC_Software_Spotlight-MUI-March-2026-.pdf). A fork states GPLv3/Apache-2.0 dual licensing **[snippet]** — [GitHub fork](https://github.com/AlexSkillen/MUI)

### Inferences
- Firmware emulator: wrap as an FMI 3.0 co-simulation FMU, with clocks for PWM edges and control ticks. Scheduled Execution fits task-partitioned controllers, less so an instruction-level emulator that owns its own scheduler.
- An instruction-set emulator often cannot roll back cheaply. Without get/set state, implicit coupling that includes the firmware is impossible; iterate only between plant ROM and field solver, and couple the firmware explicitly at its sample time.
- For distributed fields (heat-flux maps, forces on a surface) call preCICE directly through its Python or Rust binding rather than through the FMI runner.
- HELICS suits many distributed federates; it offers no evident advantage for one machine. MUI suits particle/continuum codes.

### Gaps
- FMI 3.0 clock and terminal support in individual tools was not surveyed. HELICS FMI support, upstream MUI licence and MUI Rust support are **[unverified]**.
- Rust binding feature parity with preCICE v3.5 was not checked.

## 3. Time-scale separation

### Takeaway
Average electrical losses over whole PWM or electrical periods before they reach thermal models, hold the flow frozen between updates, and re-solve the flow only when operating conditions change. Reported wall-temperature deviations for infrequent flow updates are about 5-7%.

### Cited Findings
**Electromagnetic to thermal**
- An established method averages Joule and iron losses over one magnetic period and feeds them to a transient thermal model, because the response times differ **[snippet]** — [Altair](https://altair.com/resource/using-analytical-approach-with-finite-element-analysis-for-coupling-magnetic-and-thermal-analysis-for-motors)
- Peak temperature depends on how long each loss phase lasts, so the duty profile matters, not only the overall mean **[snippet]** — [HAL, flux-switching motor](https://hal.archives-ouvertes.fr/hal-00663157/file/IEEE_TVT_23_09_2011_final_version.pdf)
- PWM harmonics add loss, and several iron-loss models coexist with no agreed best one; manufacturing, stress and modulation all matter **[snippet]** — [Politecnico di Torino](https://iris.polito.it/bitstream/11583/2972970/2/Flux%20and%20Loss%20Map%20Based%20Evaluation%20of%20the%20Efficiency%20Map%20of%20Synchronous%20Machines.pdf)

**Field-circuit multirate**
- A 2026 comparison used 10 circuit micro-steps per field step. Voltage-current exchange was the most robust; voltage-flux exchange usually gave lower error; current-flux exchange needed very small steps. Implicit Euler was more dependable than the trapezoidal rule. It reports no speed-up figures **[read]** — [arXiv 2606.03594](https://arxiv.org/html/2606.03594v1)
- Waveform relaxation between a finite-element solver and a circuit solver was shown on a boost converter and a switched reluctance motor drive; convergence depends on the interface conditions **[snippet]** — [Liège](https://orbi.uliege.be/bitstream/2268/260219/1/2016_de_co.pdf)
- The multirate PWM balance method uses PWM eigenfunctions to decouple the slow and switching scales; the abstract gives no speed-up number **[read, abstract]** — [Pels et al. 2019](https://arxiv.org/abs/1907.03719)

**Flow and conjugate heat transfer**
- Quasi-steady flow with updates every 100 s or 50 s cut computing time to 22.8% or 40% of a tightly coupled Fluent run, with duct-wall temperature deviations of 7% and 5%. The update interval was chosen from changes in a Nusselt-number correlation. One heated-duct case only **[read, abstract]** — [Engineering Computations 2017](https://www.emerald.com/insight/content/doi/10.1108/EC-03-2017-0071/full/html)
- For natural convection, a loosely coupled dual-time method took 10 s steps against 0.2 s, needed 1-2 coupling cycles per step and ran about 10 times faster in very good agreement with direct coupling. It beat the quasi-steady flow model where unsteadiness matters. Fluid and solid time scales can differ by up to 10^4 in gas turbine blades **[read]** — [Fadl, He et al.](https://ora.ox.ac.uk/objects/uuid:4e4503c0-bb8a-46f2-b396-e38072d7d532/files/m896c0b67972b1c04778b8b68f499c8b3)
- A search summary attributes a speed-up of about 240 to a related steam-turbine study; not confirmed in the paper read, which reports about 10 **[unverified]**.

### Inferences
- Average the *loss*, not the current: use mean(i²)R, never (mean i)²R. Store window energy in joules so re-binning conserves energy exactly.
- Temperature ripple lost by averaging, for on-power P, duty d, period T and local heat capacity C, is about P·d(1−d)·T/C when T is much shorter than the local time constant. Compare it with the tolerance for the *smallest* node (die, bond wire, heater trace), not the housing.
- Averaging loses EMI spectra, acoustic noise, torque ripple and die-level cycling. Keep short full-rate windows for these.
- Flow update on demand: re-solve when fan speed, geometry or (for natural convection) wall-to-air temperature difference moves the estimated heat-transfer coefficient by more than a set fraction, for example 5-10%. That threshold is a starting value, not a published one.

### Gaps
- No source quantified the temperature error caused specifically by cycle-averaging PWM or chopper loss, nor measured speed-ups for PWM-driven motors. Stepper chopper drives were not covered by any source found.

## 4. Reduced-order models

### Takeaway
LTI thermal ROMs are good to about 5% for fixed forced flow but failed at about 25% for natural convection in the same study. Change of fan speed needs an LPV or multi-point model. Every ROM must carry a validity box and an error indicator.

### Cited Findings
**Thermal**

| Case (automotive inverter against Icepak CFD) | Lumped model LPLSP | LTI ROM |
|---|---|---|
| Natural convection | 4.74% | 25.11% |
| Forced, constant velocity | 2.48% | 4.97% |
| Forced, variable velocity | 4.22% | not evaluated |

- The table above is the paper's maximum error; its caption defines it as the maximum of the mean absolute error. LTI set-up took 4140 s against 1440 s for LPLSP. LPLSP needed one CFD run per heat source (6), or 24 runs with four velocities **[read]** — [arXiv 2606.11226](https://arxiv.org/html/2606.11226)
- LTI fails there because in natural convection flow and temperature are coupled and change with time; an impulse response fitted at one velocity is wrong at another **[read]** — [same](https://arxiv.org/html/2606.11226)
- LPV recipe: linearise at seven mass-flow values, project all with the mid-range projectors, keep 5 states, interpolate. The source warns this shared projection is not guaranteed to work in general **[read]** — [MathWorks](https://www.mathworks.com/help/control/ug/create-lpv-model-and-compare-with-full-model.html)
- A patent (US 12039238) covers black-box LPV thermal ROMs scheduled on coolant mass flow **[snippet]** — [Google Patents](https://patents.google.com/patent/US12039238)
- Projection-based reduction with parametric convection boundary conditions has been applied to machine-tool thermo-mechanical models, reproducing the full FE response in the frequency range of interest **[snippet; full text blocked]** — [Computational Mechanics 2020](https://link.springer.com/doi/10.1007/s00466-020-01926-x)

**Electromagnetic**
- The flux-map motor model in section 1 matched FEA torque only in qualitative terms; no error metric is given, and its 2D FEA neglects end windings **[read]** — [MDPI Machines](https://www.mdpi.com/2075-1702/13/2/164)
- Recomputing the d-axis inductance cut voltage error in an FEM co-simulation from −6.19% to −2.63% at rated torque **[snippet]** — [NTNU 2021](https://ntnuopen.ntnu.no/ntnu-xmlui/bitstream/handle/11250/2784242/no.ntnu:inspera:79786156:47638451.pdf?sequence=1)

**Structural**
- Craig-Bampton components are small mass, damping and stiffness matrices holding static stiffness plus chosen eigenmodes; the reduced structure must be linear **[snippet]** — [COMSOL](https://doc.comsol.com/6.4/doc/com.comsol.help.sme/sme_ug_modeling.05.176.html)
- A frequency cut-off alone does not establish contact accuracy; static compliance and frequency-response convergence must both be checked **[snippet]** — [arXiv 2604.02387](https://arxiv.org/pdf/2604.02387)

**Data-driven**
- Operator inference on a parametric heat problem: maximum relative error about 2.2e-3 and roughly 6.7 times faster (small full model) **[snippet]** — [arXiv 2110.07653](https://arxiv.org/pdf/2110.07653). Semiconductor purging: 9.32% maximum error, about 142 times faster **[snippet]** — [arXiv 2504.03990](https://arxiv.org/html/2504.03990v1)
- PhysicsNeMo 26.08 adds a Gaussian-process head for per-point predictive and epistemic uncertainty, and an out-of-distribution guard is available **[snippet]** — [Release notes](https://docs.nvidia.com/physicsnemo/26.08/release-notes/index.html)

**Tools and error control**
- pyMOR: BSD-2-Clause; reduced basis, system-theoretic LTI methods and DMD; bindings for FEniCS, FEniCSx 0.10, deal.II and NGSolve. FMU export is not mentioned **[read]** — [pyMOR](https://pymor.org/). Version 2025.2.1 dated 16 April 2026 **[snippet]** — [Zenodo](https://zenodo.org/records/19605428)
- A posteriori error bounds with greedy sampling exist for parabolic problems with affine parameters **[snippet]** — [Cambridge](https://www.cambridge.org/core/product/93BF0E8E644B39B60DFD5603B8DCDF97); an adaptive method uses a surrogate of the residual estimator to decide when to call the full model **[snippet]** — [arXiv 1407.1708](https://pdf.arxiv.org/pdf/1407.1708)

### Inferences
- Triggers for a new high-fidelity run, cheapest first: (1) an input leaves the sampled box (fan speed, power, ambient, position); (2) ROMs of order r and r+k disagree beyond tolerance; (3) the residual estimator exceeds its bound (projection ROMs only); (4) energy balance does not close; (5) a held-out replay of a real trace differs beyond tolerance.
- Export route: write the state-space matrices and scheduling tables into a small hand-written FMI 3.0 FMU. This is simple because the ROM is only a matrix update per step.
- Step-response identification (Foster) gives input-output behaviour only; its internal nodes are not physical temperatures and networks cannot be cascaded as Cauer networks can. Standard knowledge, not checked against a source here.
- Prefer physics-based ROMs for sensors the firmware uses for protection. Use neural operators for wide geometry sweeps, with a physics-solver check on any design selected.

### Gaps
- libROM capabilities and version, validated neural-operator accuracy for electronics cooling, a sourced modal cut-off multiplier, and published ROM-to-FMU export from open tools: **[unverified]**.

## 5. Data formats, metadata and caching

### Takeaway
Use MCAP for the raw event trace, Parquet for averaged load tables, VTKHDF for time-varying fields and moving meshes, and SSP with SRMD for provenance. No one format covers all, and VTKHDF's specification defines no units, so unit rules must be your own.

### Cited Findings
- **MCAP**: timestamped messages with embedded schemas, attachments, key-value metadata and time/topic indexes **[snippet]** — [MCAP specification](https://mcap.dev/spec)
- **VTKHDF**: a `Steps` group holds times and per-step offsets for points, cells and connectivity, so geometry and topology may change; repeating an offset reuses static data without duplication. Covers polydata, unstructured, structured, image, AMR and composite data. All blocks in a composite must share the same step count. Units are not mentioned **[read]** — [VTKHDF specification](https://docs.vtk.org/en/latest/vtk_file_formats/vtkhdf_file_format/vtkhdf_specifications.html)
- **XDMF**: Kitware says it is not actively maintained **[snippet]** — [Kitware](https://www.kitware.com/vtk-hdf-reader/)
- **CGNS**: stores rigid motion (origin, angle, rate) separately from deforming grids, and allows zones to change per step **[read]** — [CGNS SIDS](https://cgns.org/standard/SIDS/time.html). It has explicit dimensional-units nodes **[snippet]** — [CGNS hierarchy](https://cgns.org/standard/SIDS/hierarchy.html)
- **openPMD** 1.1.0: every record has `unitSI` and a seven-element `unitDimension`; time has `timeUnitSI`; provenance attributes include software, version, date and machine. Defines regular meshes only, not unstructured **[read]** — [openPMD standard](https://github.com/openPMD/openPMD-standard/blob/latest/STANDARD.md)
- **ADIOS2** with Fides can feed ParaView in situ without writing adaptors, though ParaView will probably need building against the same ADIOS **[snippet]** — [Fides](https://fides.readthedocs.io/en/latest/paraview/paraview.html)
- **3MF Toolpath Extension** v1.0.0: open format; laser power (W), speed, focus offset, spot radius, per-layer parts and multi-laser synchronisation. Built around laser powder-bed fusion, also covering other layer-based laser processes and multi-axis deposition **[snippet]** — [3DPrint.com](https://3dprint.com/337679/3mf-toolpath-extension-v1-0-0-an-open-lpbf-build-format-proven-in-production/)
- **G-code to heat source**: a published script converts sliced G-code to an event series of time, x, y, z and an extrusion on/off flag, which activates Abaqus elements **[read]** — [MDPI Materials 18(19) 4537](https://mdpi.com/1996-1944/18/19/4537)
- **SSP-LS-Traceability** 1.0.0 (29 August 2025): SRMD describes a resource with optional SHA3-256 checksum; STMD records the seven phases of the credible simulation process with links **[read; date from snippet]** — [Specification](https://ssp-standard.org/ssp-ls-traceability/1.0.0)
- **Caching**: Consist computes a run signature as SHA256(code hash, config hash, input hash), passes it down the chain, and stores provenance in DuckDB **[read]** — [Consist](https://eta-publications.lbl.gov/sites/default/files/2026-10/consist_provenance-aware_caching_and_queryable.pdf). AiiDA skips runs with identical inputs using its provenance graph **[snippet]** — [AiiDA 1.0](https://arxiv.org/pdf/2003.12476). Workflow Run RO-Crate is an exchange format for run provenance **[snippet]** — [arXiv 2312.07852](https://arxiv.org/html/2312.07852v2)

### Inferences
- Size check: 20 float32 channels at 10 microseconds for 10 minutes is 4.8 GB uncompressed. Store edges and events rather than fixed-rate samples where possible.
- Suggested load table (Parquet), one row per body and window: `t_start_s, t_end_s, body_id, energy_J, i_rms_A, speed_rad_s, force_N[3], pose[7], coil_temp_K`. Column names carry SI units; add openPMD-style `unitSI`/`unitDimension` to field files as attributes.
- Moving parts: store the static mesh once plus a pose trace, and let each solver apply rigid motion. Write deformed meshes only when deformation is a result.
- Cache key: hash of geometry, mesh settings, material data, solver version or container digest, solver settings, *canonicalised* load table, and random seed. Round loads to a declared tolerance before hashing, or harmless floating-point changes defeat the cache.
- Use the motion the firmware actually executed (step edges) as the heat-source path, not the G-code. G-code gives the commanded path and omits acceleration planning, input shaping and faults. This is the main added value of firmware-in-the-loop here.

### Gaps
- Parquet, HDF5 and ADIOS2 performance were not benchmarked. No open standard for a time-resolved fused-filament heat source was found; the event series above is one group's convention.

## 6. Verification, validation, uncertainty and credibility

### Takeaway
Verify each solver (mesh and time step), verify the coupling and averaging separately, then validate against measurements. Record credibility by the NASA-STD-7009B factors and package it with SSP traceability files.

### Cited Findings
- ASME lists V&V 10-2019 (solid mechanics), V&V 20-2009 (CFD and heat transfer) and V&V 40-2018 (medical devices); newer material uses the prefix VVUQ. Later editions may exist **[snippet]** — [ASME](https://www.asme.org/codes-standards/publications-information/verification-validation-uncertainty)
- The V&V 20 uncertainty procedure defaults to three meshes with the grid convergence index (GCI) **[snippet; source page not isolated]** — [OSTI 2406787](https://www.osti.gov/servlets/purl/2406787)
- NASA-STD-7009B (approved 5 March 2024) has 43 requirements. Model capability factors: data pedigree, verification, validation, technical review, process management. Results factors: use assessment, input pedigree, uncertainty characterisation, results robustness, technical review, process management **[read]** — [NASA-STD-7009B](https://standards.nasa.gov/sites/default/files/standards/NASA/B/1/NASA-STD-7009B-Final-3-5-2024.pdf)
- It also requires records of the domains of verification and validation, and explicit warnings when model limits or assumptions are violated **[read]** — [same](https://standards.nasa.gov/sites/default/files/standards/NASA/B/1/NASA-STD-7009B-Final-3-5-2024.pdf)
- SSP traceability supports the credible simulation process on open standards and can be scaled down for less critical work **[read]** — [NAFEMS 2026](https://www.nafems.org/events/nafems/2026/the-ssp-traceability-standard-a-data-standard-supporting-the-credible-simulation-process-for-system-simulation-as-a-building-block-for-simulation-governance/)
- Uncertainty tools: OpenTURNS (journal paper September 2026) **[snippet]** — [JOSS](https://joss.theoj.org/papers/10.21105/joss.10484); SALib 1.5.2 **[snippet]** — [Zenodo](https://zenodo.org/records/17330349); Dakota 6.22 reported **[snippet]** — [Dakota](https://dakota.sandia.gov/); UQpy 4.1, MIT licence, 2023 **[snippet]** — [NSF PAR](https://par.nsf.gov/servlets/purl/10558407)

### Inferences
- Split the error budget into: mesh (GCI), time step, load averaging, coupling window, ROM against solver, and input uncertainty. Halving the averaging window and the coupling window each gives a cheap estimate of its own term.
- Run uncertainty studies on the ROM, then confirm a few extreme points in the full solver.
- Likely dominant unknowns are contact resistance, iron loss and convection coefficients rather than solver discretisation. Screen with SALib before refining meshes.
- The ROM validity box maps directly onto the NASA "domain of validation" record; put it in the SRMD file and have the runtime raise a warning on exit from it.

### Gaps
- Current licences and release dates of the uncertainty tools, and any ASME edition newer than those listed, are **[unverified]**.

## 7. Published case studies

### Takeaway
Each requested area has partial precedents. None found joins unmodified production firmware to a field solver over minutes of machine time.

### Cited Findings
**Motor drives**
- Synopsys describes field-oriented motor control software on an Infineon AURIX TC4x virtual prototype (vendor paper) **[snippet]** — [Synopsys](https://www.synopsys.com/content/dam/synopsys/verification/white-papers/model-based-design-and-vecu-wp.pdf)
- General Motors combined a virtual ECU with electric-drive plant models; the vendor's story title claims testing time was halved **[snippet]** — [MathWorks](https://www.mathworks.com/company/user_stories/gm-virtual-ecus-accelerate-automotive-testing.html)
- Neither summary mentions a finite-element field solver in the loop.

**3-D printers**
- G-code-driven Abaqus thermo-mechanical model of a Prusa i3 MK3 print: average displacement deviation 10.6%, 27,512 elements, 0.01 s steps while printing, 2,220 s CPU. Validated on one thin two-layer part **[read]** — [MDPI Materials](https://mdpi.com/1996-1944/18/19/4537)
- A voxel and octree framework driven by G-code runs faster than the physical print; feedback to the machine is future work, and the abstract gives no measured validation **[read, abstract]** — [Gamdha et al. 2023](https://arxiv.org/abs/2305.07120)
- An ABS study reports maximum error under 10% against infrared measurement **[snippet]** — [NSF PAR](https://par.nsf.gov/servlets/purl/10140524)

**Robots**
- An LSTM-based network predicts joint motor temperature from joint torque on a seven-joint arm: on unseen data RMSE 0.007-0.163 °C, maximum error 0.43 °C, from 16 small datasets. It is data-driven, not field-based, and the test profiles come from the same robot **[read]** — [La and Kaigom 2025](https://arxiv.org/pdf/2509.12739v1)

**CT scanners**
- A patent describes a digital twin that estimates X-ray anode temperature before a scan sequence, since it cannot be measured in real time in a standard tube, and adjusts parameters near the limit. No validation data **[snippet]** — [US 12389516](https://patents.google.com/patent/US12389516)
- A CT simulator validated against a clinical 320-row scanner covers image quality, not heat or mechanics **[snippet]** — [PMC10904672](https://pmc.ncbi.nlm.nih.gov/articles/PMC10904672)
- An Oak Ridge paper covers transient thermal modelling and validation of a high-voltage X-ray source; access was refused **[snippet]** — [ORNL](https://impact.ornl.gov/en/publications/transient-thermal-modelling-and-validation-in-high-voltage-x-ray-/)

### Inferences
- Printer thermal and motor thermal cases are the best first targets: precedents exist, thermal scales are slow, and validation needs only thermocouples or an infrared sensor.
- Recommended order: (1) trace export with energy-conserving averaging; (2) one-way replay into a thermal FEM or CFD case; (3) LTI/LPV ROM as an FMU feeding the emulated temperature sensor; (4) flux-linkage maps for motors; (5) preCICE live coupling for short windows.

### Gaps
- No validated CT gantry digital twin combining firmware, heat and mechanics was found, and no stepper-motor case with firmware and FEM. The search was not exhaustive.
