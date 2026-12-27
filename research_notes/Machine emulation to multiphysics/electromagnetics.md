# Open-source electromagnetic simulation for motors, cables and high-voltage parts (state: 25 December 2026)

Marking used here:
- "Search extract" = read only as a search-engine extract of the source, not in the full text.
- "Own calculation" / "Own judgement" = not from a source.
- Release and licence data came from the GitHub API on 25 December 2026.

## 1. Which solver for which job (comparison and licences)

### Takeaway
Use Elmer as the main 2-D/3-D low-frequency solver, called as a separate process, and FEMM/xFEMM or GetDP for fast 2-D motor tables. NGSolve (LGPL) is the best library base for a purpose-built solver. Palace, openEMS and gprMax are not motor solvers; Palace is useful for linear cable L/C matrices, and openEMS for radiated EMI.

### Cited Findings

**Release, activity, licence**

| Tool | Latest release found | Last push | Licence |
|---|---|---|---|
| Elmer | 26.2, 28 Apr 2026 | 25 Dec 2026 | LGPL core, GPL for most physics modules — [repo](https://github.com/ElmerCSC/elmerfem), [policy](https://raw.githubusercontent.com/ElmerCSC/elmerfem/devel/license_texts/ElmerLicensePolicy.md) |
| GetDP | 3.5.0, 13 May 2022 (stable), plus undated development snapshots | not checked | GPL v2 or later — [getdp.info](https://getdp.info/) |
| FEMM | 4.2, build of 22 Oct 2023 | not checked | Aladdin Free Public License — [download page](https://www.femm.info/wiki/Download) |
| NGSolve | v6.2.2607, 1 Oct 2026 | 23 Dec 2026 | LGPL-2.1 — [repo](https://github.com/NGSolve/ngsolve) |
| MFEM | 4.10, 1 Sep 2026 | 25 Dec 2026 | BSD-3 — [repo](https://github.com/mfem/mfem) |
| FEniCSx (DOLFINx) | 0.12.0, 11 Dec 2026 | 24 Dec 2026 | LGPL-3.0 — [repo](https://github.com/FEniCS/dolfinx) |
| MOOSE | no GitHub release entry | 25 Dec 2026 | LGPL-2.1 — [repo](https://github.com/idaholab/moose) |
| Palace | 0.20.0, 23 Nov 2026 | 24 Dec 2026 | Apache-2.0 — [repo](https://github.com/awslabs/palace) |
| openEMS | 0.37.0, 9 Oct 2026 | 23 Dec 2026 | GPL-3.0 — [repo](https://github.com/thliebig/openEMS) |
| gprMax | 4.0.2, 24 Nov 2026 | 23 Dec 2026 | GPL-3.0 — [repo](https://github.com/gprMax/gprMax) |
| bempp-cl | 0.4.2, 1 Apr 2025 | 21 Sep 2026 | MIT — [repo](https://github.com/bempp/bempp-cl) |
| Pyleecan | 1.5.2, 26 Mar 2024 | 19 Nov 2026 | Apache-2.0 — [repo](https://github.com/Eomys/pyleecan) |
| SyR-e | 26.3.1, 21 Dec 2026 | 21 Dec 2026 | Apache-2.0 — [repo](https://github.com/SyR-e/syre_public) |
| FastHenry2 | no release entry | 28 Sep 2026 | GitHub detects none; vendor site says LGPL (search extract) — [repo](https://github.com/ediloren/FastHenry2), [vendor](https://www.fastfieldsolvers.com/dwnld02.htm) |
| FasterCap (FastCap successor) | no release entry | 25 Oct 2019 | LGPL-2.1 — [repo](https://github.com/ediloren/FasterCap) |

**Elmer**
- LGPL covers the ElmerSolver main library. ElmerGUI, ElmerGrid and "most of the existing physical modules" are GPL — [Elmer licence policy](https://raw.githubusercontent.com/ElmerCSC/elmerfem/devel/license_texts/ElmerLicensePolicy.md)
- Version 26.1 added GPU linear-solver interfaces: AMGX (NVIDIA) and rocALUTION. Both need build flags — [26.1 notes](https://raw.githubusercontent.com/ElmerCSC/elmerfem/devel/ReleaseNotes/release_26.1.md)
- 26.1 also added, or lists: circuit coupling for stranded coils, a Darwin model, homogenised loss for stranded coils, a tool that starts 3-D machine runs from 2-D results, p-multigrid for second-order H(curl), and a cyclic-convergence check first written for synchronous machines — [26.1 notes](https://raw.githubusercontent.com/ElmerCSC/elmerfem/devel/ReleaseNotes/release_26.1.md)
- Rotation is handled with mortar finite elements between rotor and stator meshes — [PRACE white paper](https://prace-ri.eu/wp-content/uploads/wp99.pdf)
- A 2015 VTT test ran a circuit-driven 3-D induction motor with real B-H curves and speed solved from the equation of motion. It scaled to 60 CPUs with rotation, and to about 500 without — [VTT report](https://sarjaweb.vtt.fi/julkaisut/muut/2015/VTT-R-04618-15.pdf)
- In that report parallel 3-D rotation needed a special prismatic mesh extruded from 2-D (2015 state) — [VTT report](https://sarjaweb.vtt.fi/julkaisut/muut/2015/VTT-R-04618-15.pdf)
- A 2026 Chalmers thesis reports Elmer 2-D in good agreement with Ansys Maxwell 2-D for a Prius motor, and Elmer 3-D with 2-D for back-EMF harmonics (search extract) — [Chalmers](https://odr.chalmers.se/items/2d6b0f18-5bfb-4d28-b5a3-dee889d347f1/full)

**GetDP/ONELAB**
- 1-D, 2-D, axisymmetric and 3-D; static, transient and harmonic; coupling to lumped circuits; direct solver MUMPS through PETSc. MPI needs a source build — [getdp.info](https://getdp.info/)
- Its moving band works in 2-D; VTT found 3-D rotation limits "more severe" than Elmer's (2015) — [VTT report](https://sarjaweb.vtt.fi/julkaisut/muut/2015/VTT-R-04618-15.pdf)
- A PyEMMO package page says its models fail with GetDP 3.6.0 (search extract), so a version newer than the 3.5.0 on the home page seems to exist — [PyPI](https://pypi.org/project/pyemmo/1.4.1rc1/)

**FEMM**
- 2-D and axisymmetric only: magnetics, electrostatics, heat flow and current flow. A Windows program with Lua and a Python interface (pyFEMM) — [download page](https://www.femm.info/wiki/Download)
- No time-dependent solver and no rotation model as of 2015 — [VTT report](https://sarjaweb.vtt.fi/julkaisut/muut/2015/VTT-R-04618-15.pdf). A sliding-band air-gap feature was added later (search extract) — [FEMM wiki](https://femm.info/wiki/SlidingBand)
- The wiki home page now links a "FEMM 5" download, but the download page describes only 4.2 — [home](https://www.femm.info/wiki/HomePage), [download](https://www.femm.info/wiki/Download)

**NGSolve, MFEM, FEniCSx**
- NGSolve publishes a TEAM 24 notebook: 3-D H(curl) order 3, nonlinear B-H, coil circuit equation, 31,053 elements. The saved output shows Newton stalling near 3e-6 against a 1e-8 tolerance and stopped by hand in the first time step, so it is not a finished validation — [notebook](https://ngsolve.github.io/TEAM-problems/TEAM-24/team24.html)
- NGSolve GPU offload was redesigned with common CUDA/Metal kernels compiled at run time (search extract) — [forum](https://forum.ngsolve.org/t/gpu-support-for-cuda-and-metal/3880)
- MFEM's ready-made programs cover electrostatics, linear magnetostatics, eddy current with Joule heating, full wave and single-particle tracking. None describes nonlinear B-H or motion — [MFEM](https://mfem.org/electromagnetics/)
- A FEniCSx motor study used the A-V formulation with a constant relative permeability of 100 for steel, and a velocity term instead of a moving mesh. It is not a saturating motor model — [McDonagh 2022](https://uhra.herts.ac.uk/id/eprint/9697/1/1-s2.0-S0168874X22000312-main.pdf)

**Palace, openEMS, gprMax, bempp**
- Palace solves eigenmode, driven, transient full-wave, electrostatic and magnetostatic problems, the last two for capacitance and inductance matrices; CUDA and HIP GPUs — [docs](https://awslabs.github.io/palace/stable/)
- No B-H saturation or motion feature was found in the Palace docs front page or in a keyword search of its changelog — [docs](https://awslabs.github.io/palace/stable/), [changelog](https://raw.githubusercontent.com/awslabs/palace/main/CHANGELOG.md)
- openEMS is 3-D FDTD, multi-threaded CPU, Python and Octave scripting, near-to-far-field conversion. Its README lists no GPU engine — [README](https://raw.githubusercontent.com/thliebig/openEMS/master/README.md)
- gprMax 4 runs on CUDA, OpenCL, Metal and MPI — [README](https://raw.githubusercontent.com/gprMax/gprMax/master/README.rst)
- bempp-cl offers Laplace, Helmholtz and Maxwell boundary-element kernels through Python — [README](https://raw.githubusercontent.com/bempp/bempp-cl/main/README.md)

**Motor-design layers**
- SyR-e (Matlab/Octave) needs FEMM; v26.1 (April 2026) added xFEMM as an alternative. Its syreDrive part builds Simulink or PLECS drive models from flux maps (search extract) — [Zenodo](https://zenodo.org/records/19664745), [Polito](https://iris.polito.it/bitstream/11583/2980515/1/2023_PCIM.pdf)

**Licence: linking or calling**
- The GNU FAQ: pipes, sockets and command-line arguments are normally used between separate programs; modules linked in one address space almost surely form one program. Exchange of complex internal data structures can still make them one program, and courts decide — [GNU FAQ mirror](https://www.southampton.ac.uk/~qs2g22/mirror/www.gnu.org/licenses/gpl-faq.html)

**GPU warning for the Tesla V100**
- CUDA Toolkit 13.0 removed compilation and library support for Maxwell, Pascal and Volta. CUDA 12.x still builds for them (search extract) — [NVIDIA archive](https://docs.nvidia.com/cuda/archive/13.4.2/cuda-features-archive/index.html)
- NVIDIA advises driver branch 580 with CUDA 12.9 for these GPUs, with branch support until some time in 2028 (search extract) — [NVIDIA blog](https://developer.nvidia.com/blog/?p=102958)

### Inferences
- The V100 is a Volta card. Every GPU solver build must therefore be pinned to CUDA 12.x; ready-made binaries built with CUDA 13 will not run on it.
- Safe pattern for an MIT/Apache Rust program: write the mesh and case file, start the solver as a child process, read VTU/CSV back. This suits Elmer, GetDP, openEMS and gprMax (GPL).
- LGPL libraries (NGSolve, DOLFINx, MOOSE, libelmersolver) can be used by linking if the user can replace the library, which in practice means dynamic linking. Rust links statically by default, so take care.
- MFEM (BSD), Palace (Apache) and bempp-cl (MIT) can be linked or bundled freely; check their optional dependencies separately.
- FEMM's Aladdin licence is not an OSI-style open licence and restricts commercial distribution. Let the user install it; do not bundle it. (Own knowledge of that licence; its text was not read.)
- Own judgement per job:

| Job | First choice | Second opinion |
|---|---|---|
| BLDC, brushed DC: torque, back-EMF, inductance, saturation | 2-D nonlinear: FEMM/xFEMM or GetDP static sweeps; Elmer 2-D transient | Elmer 3-D for end effects, short stacks |
| Hybrid stepper | Elmer 3-D nonlinear, laminated steel as anisotropic | TEAM 13/20 first, then measured holding torque |
| Cable R/L/C | 2-D FEM cross-section (Elmer, FEMM, GetDP) | Palace or FastHenry/FasterCap for 3-D bends and connectors |
| Radiated EMI above some MHz | openEMS, driven by cable current from the circuit model | gprMax on the V100 |
| High-voltage field | Elmer electrostatics | Palace electrostatics |

### Gaps
- Pyleecan's current solver coupling was not checked. MOOSE was checked only for licence and activity.
- FEMM 5: no release date, licence or feature list found.
- Whether Elmer's AMGX path handles rotating nonlinear H(curl) machine models well: no published result found.
- The GNU FAQ was read on a university mirror because gnu.org did not answer.

## 2. Why FDTD is wrong for motor-frequency fields, and what is right

### Takeaway
An explicit FDTD step is limited by the speed of light across one cell. For a motor air-gap mesh that means about 10^11 steps per 50 Hz cycle. The right model is magnetoquasistatic: the magnetic vector potential formulation (A or A-V) with nonlinear B-H and implicit time steps.

### Cited Findings
- Under the Courant condition the time step falls with cell size, so the number of steps for a fixed physical time grows as 1/Δx (search extract) — [Flexcompute lecture](https://flexcompute.com/fdtd101/Lecture-7-Time-step-size-and-CFL-condition-in-FDTD)
- A low-frequency FDTD review says the required steps rise as frequency falls until the problem becomes "totally impractical" (search extract) — [Panayappan 2015](https://dn710007.ca.archive.org/0/items/articles_fermat/Panayappan-ART-2015-Vol11-Sep_Oct-003.pdf)
- Work-arounds exist, such as artificially reducing the speed of light for eddy-current FDTD (search extract) — [arXiv 2011.03075](https://arxiv.org/pdf/2011.03075)
- Elmer's 3-D machine work uses edge (Whitney) elements for the A-V formulation — [VTT report](https://sarjaweb.vtt.fi/julkaisut/muut/2015/VTT-R-04618-15.pdf)
- A published PWM-fed induction machine study used eddy-current FEM with 10,753 steps of 2^-20 s (about 1 microsecond) on 4,449 unknowns, with GetDP — [arXiv 1912.03106](https://arxiv.org/pdf/1912.03106)

### Inferences
Own calculation, cubic cells, Δt = Δx / (c·√3):

| Cell | Δt | Steps for one 50 Hz cycle (20 ms) | Steps for 1 µs |
|---|---|---|---|
| 0.05 mm (stepper air gap) | 9.6e-14 s | 2.1e11 | 1.0e7 |
| 0.1 mm | 1.9e-13 s | 1.0e11 | 5.2e6 |
| 1 mm (cable) | 1.9e-12 s | 1.0e10 | 5.2e5 |
| 2 mm (cable, chassis) | 3.9e-12 s | 5.2e9 | 2.6e5 |

- A 42 mm cube at 0.1 mm has 7.4e7 cells. At an assumed 1e9 cell updates per second, one 50 Hz cycle takes about 240 years. An implicit FEM run needs hundreds to thousands of steps for the same cycle.
- FDTD also has no practical route to saturating laminated steel with a moving rotor in these tools.
- FDTD is right for cable and enclosure radiation in the tens to hundreds of MHz, where 1 µs needs only about 10^5 to 10^6 steps.
- Displacement current is negligible in the motor itself: the wavelength at 1 kHz is 300 km.
- Formulation choice: 2-D A_z for long-stack machines; 3-D A-V with edge elements where eddy currents flow; Darwin or a circuit model when winding capacitance matters (chopping edges).
- Steel skin depth is about 0.8 mm at 50 Hz (relative permeability 4000, 2e6 S/m), so solid steel parts need sub-millimetre layers at the surface.

### Gaps
- No source gives a step count for a motor at 50 Hz; the table is own calculation.

## 3. Fast and precise motor models for circuit and firmware co-simulation

### Takeaway
Sweep static FEM over currents and rotor angle, store flux linkage and torque, and integrate dψ/dt = v − R·i at run time. A published case ran about 50 times faster than direct FEM coupling, with peak current error of 0.019 A at a 125 A peak. That excellent figure applies to phase current, not to every quantity.

### Cited Findings
- Study of a 60 kW, 48-slot 8-pole IPM motor at 3000 rpm with 10 kHz PWM: 3-D look-up tables against 2-D FEM co-simulation — [NVH model comparison](https://zenodo.org/records/7067220/files/06_ComparativestudybetweenPMSMmodelsusedforNVHsystem-levelsimulation-NCR-2-6.pdf)
  - Table build: 7 × 7 current points = 49 FEM runs of 20 minutes, about 16.5 hours, once per motor.
  - One electrical period: 8 minutes by co-simulation, 9.7 seconds by table (about 50×).
  - Largest absolute error of the switching-frequency current harmonics: 0.019 A, or 0.015 % of the peak current.
  - Relative error of small harmonics: average below 15 %, one outlier 45.89 %. Radial force harmonics reached 90 % relative error at the low-current point.
- PM motor study with 26 × 26 current points and 73 rotor angles (49,348 static FEMM solutions), storing flux, torque and inductance — [MDPI Mathematics 2022](https://mdpi.com/2227-7390/10/20/3880)
  - Table model against measured torque: 2.13 % (generator), 3.26 % (motor), average 1.74 % and maximum 4.1 % over a current-angle sweep.
  - Pure FEM torque against measurement was off by 18.8 %; the authors attribute this to iron loss that static FEM leaves out. They added iron loss analytically.
- A TU Delft thesis validates a FEM model of a bipolar hybrid stepper and extracts its nonlinear behaviour into look-up tables (search extract; file is restricted) — [TU Delft](https://repository.tudelft.nl/file/File_f3e95150-7890-4e07-ac1e-8db1a15dea34)
- A tooth-layer-unit method for hybrid steppers combines stored field solutions with a magnetic circuit; reported checks of its assumptions are errors under 3 %, and static torque is compared with a prototype — [UTS paper](https://opus.lib.uts.edu.au/bitstream/10453/166986/2/91_publication_00285.pdf)
- FEMM averages Maxwell stress over a band in the air gap (Arkkio-type method) for torque (search extract) — [FEMM wiki](https://femm.info/wiki/SlidingBand)

### Inferences
- Recommended model (own judgement):
  - State: ψ_a, ψ_b (stepper) or ψ_d, ψ_q (BLDC). Look up i(ψ, θ), then torque T(i, θ).
  - Build ψ and T from one co-energy surface W'(i, θ): ψ = ∂W'/∂i and T = ∂W'/∂θ. The model then cannot create or destroy energy. Use smooth splines, not linear interpolation, because derivatives set the inductance.
  - Keep the zero-current torque as its own detent table.
  - Add iron loss as a speed- and flux-dependent resistor, copper resistance as a function of temperature, and winding capacitance as a separate high-frequency network.
- Suggested stepper table: 21 × 21 currents × 45 angles over one tooth pitch is about 20,000 static solves. At an assumed 1 second per 2-D solve that is about 5.5 core-hours, or 1 hour on 6 cores. In 3-D this grid is too large: use about 7 × 7 × 15 = 735 solves plus symmetry.
- A table evaluation is cheap enough for every PWM edge or chopper comparator event. Direct FEM coupling should serve only as a check on a few operating points.
- Brushed DC (RC servo) motors need less: the back-EMF constant with angle ripple, inductance against current, brush drop and friction.
- Static tables miss magnet and solid-steel eddy currents and hysteresis. Check these with transient FEM if fast chopping matters.

### Gaps
- No published stepper-specific error between a table model and direct FEM coupling was found.
- No open tool was found that directly builds stepper ψ(i_a, i_b, θ) tables; Pyleecan and SyR-e centre on other machine types (not verified in depth).

## 4. Validation benchmarks and typical errors

### Takeaway
Use TEAM 13, 20, 24, 30 and 32 as the test ladder, then measured motor data. Expect a few percent when dimensions and steel data are known, and 15 to 20 % when they are not.

### Cited Findings
- The TEAM list gives a PDF for each problem. The useful ones are — [Compumag TEAM](https://www.compumag.org/wp/team/)
  - 7: asymmetrical conductor with a hole (eddy currents)
  - 13: 3-D nonlinear magnetostatics
  - 20: 3-D static force
  - 21: stray-field loss family
  - 23: forces in permanent magnets
  - 24: nonlinear time-transient rotational test rig
  - 28: electrodynamic levitation
  - 30a: induction motor analyses
  - 32: vector hysteresis
  - 33a/33b: local magnetic and electric force
- TEAM 24 supplies measured torque, coil current, search-coil flux and field against time — [problem 24](https://www.compumag.org/wp/wp-content/uploads/2018/06/problem24.pdf)
- TEAM 20: 13 codes from 11 groups were compared with each other and with experiment (search extract) — [COMPEL 1995](https://doi.org/10.1108%2Feb010138). One vendor reports −1.71 T against −1.75 T, about 2 % (search extract) — [EMWorks](https://emworks.com/application/matching-team-20-benchmark-results-with-emworks)
- Hybrid stepper, 3-D FEM against a 1 Nm prototype: under 5 % difference, but only after the air gap and stacking factor were adjusted to fit — [Craiu and Ichim 2025](https://journal.iem.pub.ro/rrst-ee/article/download/1366/554/12804)
  - Air gap 0.12 mm changed to 0.15 mm: 15 % less holding torque.
  - Stacking factor 0.98 changed to 0.97: about 5 % less.
  - The authors state that 2-D models with added analytical conditions fail to give accurate results for hybrid steppers.
- Another hybrid stepper paper reports a 17.2 % maximum deviation of calculated holding torque from measurement (search extract) — [IEEE 9425647 or a neighbouring result; exact paper not confirmed](https://ieeexplore.ieee.org/document/9425647)
- Linear 3-D FEM gave about twice the cogging torque of nonlinear FEM in one hybrid stepper example (search extract) — [IEEJ 2003](https://www.jstage.jst.go.jp/article/ieejias/123/8/123_8_964/_article/-char/en)
- Laser-cut lamination damage raised modelled iron loss by up to 24 %; data sheets leave out manufacturing effects (search extract) — [Chalmers](https://odr.chalmers.se/bitstreams/a98c116b-272e-4422-aee0-300be270927f/download)
- FEniCSx against Ansys Maxwell on a 3-D PM motor: up to 7 % flux-density deviation in static parts, 34 % inside the rotor. The authors suggest different formulations or treatment of rotation as causes — [McDonagh 2022](https://uhra.herts.ac.uk/id/eprint/9697/1/1-s2.0-S0168874X22000312-main.pdf)

### Inferences
- Geometry tolerance, not the solver, limits stepper precision. Report torque as a band from an air-gap tolerance sweep, not as one number.
- Realistic targets (own judgement): back-EMF and flux linkage 2 to 5 %; torque 3 to 5 % for BLDC; stepper holding torque 5 to 20 % without calibration; iron loss 20 to 30 % or worse without measured steel data.
- One measured back-EMF curve and one holding-torque point per motor are the cheapest way to improve accuracy.

### Gaps
- No published Elmer or GetDP error table on TEAM 20, 24 or 30 was found. These should be run as own acceptance tests.
- The NGSolve TEAM 13 page exists, but its results could not be read.

## 5. Cables: R/L/C, crosstalk and EMI

### Takeaway
Extract per-metre R(f), L(f) and C from a 2-D cross-section, solve a multiconductor transmission line in the circuit simulator, and use FDTD only for radiation. One study reports 5 to 10 % error for R-L-C and 7 to 15 % for drive waveforms.

### Cited Findings
- 2-D FEM extraction for three-phase drive cables: predicted against measured R-L-C within 5 to 10 %; simulated drive waveforms within 7 to 15 % for 10 ft to 1000 ft (search extract) — [IEEE 4025315](https://bvbvf1.bib-bvb.de/vufind/PrimoRecord/cdi_ieee_primary_4025315)
- For segmented cables, 2-D gave nearly the same AC/DC resistance ratio as 3-D at far lower cost (search extract) — [MDPI Machines 2025](https://mdpi.com/2075-1702/13/3/189)
- A single Π or Γ section is typically not enough at high frequency; distributed line models are more accurate but costlier (search extract; the exact source among the results is uncertain) — [search result set led by NASA](https://ntrs.nasa.gov/api/citations/20230012466/downloads/20230012466.pdf)
- A multiconductor model of cable plus stator winding was checked against a 60 kW PM motor (search extract) — [White Rose](https://eprints.whiterose.ac.uk/169908/1/20-TIE-2738_Final.pdf)
- Frequency-dependent resistance is easily overlooked in high-frequency cable models (search extract) — [Energies 2021](https://vbn.aau.dk/ws/files/436741470/energies_14_01155_v2.pdf)
- Common-mode cable current is the main driver of 30 to 300 MHz radiation in one wide-bandgap drive study (search extract) — [NSF PAR](https://par.nsf.gov/servlets/purl/10565274)
- Palace writes capacitance and inductance matrices from static solves — [docs](https://awslabs.github.io/palace/stable/)

### Inferences
- Workflow (own judgement):
  1. Take the bundle cross-section and lengths from the CAD harness.
  2. Solve electrostatics for the C matrix and time-harmonic magnetics for R(f) and L(f), 10 Hz to 30 MHz.
  3. Fit a ladder network or line model for the circuit simulator.
  4. Drive it with real PWM or chopper edges from the emulated firmware and include the motor's high-frequency impedance.
  5. Feed the common-mode current into openEMS for the far field.
- Section length should stay below about a tenth of the wavelength. At 30 MHz in cable that is about 0.6 m, so 1 to 3 m machine cables need several sections.
- Twisted pairs need the 2-D result corrected or averaged over the twist. FastHenry covers partial inductance of 3-D bends.
- For EMI, the motor's winding-to-frame capacitance and the ground path matter as much as the cable. Without them, treat results as comparisons between designs, not as a compliance forecast.

### Gaps
- No source with a dB error for radiated emission against measurement was found.
- No open tool was found that does the whole chain from CAD harness to radiated emission.

## 6. CT X-ray tube and laser tube

### Takeaway
No single open tool covers the X-ray tube. Combine Elmer (electrostatics, magnetostatics, anode heat) with a particle code such as WarpX for space charge. For the laser tube, solve the insulation field with FEM and treat the discharge as a measured circuit element.

### Cited Findings
- Commercial practice: Opera recomputes the electrostatic field after each trajectory pass until space charge converges (search extract) — [3DS](https://www.3ds.com/products/simulia/blog/x-ray-tube-simulation-opera-part-2)
- A CT tube with two magnetic quadrupole lenses was simulated in CST: 0.2 × 0.6 mm focus at 1 A with flying focus (search extract) — [researching.cn](https://www.researching.cn/ArticlePdf/m00012/2022/34/2/024001.pdf)
- WarpX has lab-frame and relativistic electrostatic modes, an electro-magnetostatic mode, embedded boundaries from STL files with set potentials, and GPU support — [WarpX docs](https://warpx.readthedocs.io/en/latest/usage/parameters.html)
- OPALX is active: release 1.2.0 on 17 Dec 2026 — [repo](https://github.com/opalx-project/OPALX). Its fit for X-ray tubes was not checked.
- Coil deflection of the focal spot depends on tube voltage, so calibration values are stored per voltage (search extract) — [US5550889](https://patents.google.com/patent/US5550889)
- Rotating anodes: Müller's formula gives the permissible power from conductivity, density, heat capacity, track speed and spot size, in adequate agreement with experiment for normal conditions (search extract) — [IUCr Tables](https://it.iucr.org/Cb/ch4o2v0001/sec4o2o1o3o1/)
- Conventional spots are limited by heat conduction, very narrow fast ones by heat capacity (search extract) — [Med. Phys. 2022](https://push-zb.helmholtz-munich.de/deliver.php?id=33229)
- Focal-track speed limit for metal anodes is about 100 m/s (search extract; page blocked) — [PMC11568210](https://pmc.ncbi.nlm.nih.gov/articles/PMC11568210)
- Elmer users have run electrostatics of a high-voltage bushing with MPI (search extract) — [Elmer forum](https://elmerfem.org/forum/viewtopic.php?p=30107)
- FEM field peaks at sharp corners depend on the mesh; one paper averages the field over a small volume instead (search extract) — [Unimore 2018](https://iris.unimore.it/retrieve/e31e124d-f5d5-987f-e053-3705fe0a095a/796-Research%20Article-3122-1-10-20180919.pdf)
- CO2 laser tubes show negative differential resistance at low frequency (about 1 kHz), offset with a ballast resistor (search extract) — [US3758877](https://patents.google.com/patent/US3758877A/en)
- Patent example, about 1 m tube at 40 Torr: about 7 kV running voltage and a higher starting voltage (search extract) — [US4417340](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/4417340)

### Inferences
- At 120 kV electrons reach about 0.59 c (own calculation, γ = 1.23), so particle motion must be relativistic. The field solve can stay electrostatic plus coil field.
- Suggested tube chain (own judgement):
  1. Elmer electrostatics for cathode cup and anode; Elmer magnetostatics for the steering coils.
  2. WarpX in relativistic mode for the beam and spot shape, with emission set by temperature or space-charge limit.
  3. Elmer transient heat for the anode: moving heat source over the focal track, radiation cooling between scans. Use Müller's formula as a check.
- The tube then becomes tables for co-simulation: tube current against filament current and kV, spot shift against coil current and kV, and anode heat storage. Dose and image work belongs in Geant4 or similar, outside this scope.
- Laser tube: a strike voltage, a falling V-I curve and a ballast or current-regulated supply give the firmware what it needs. Full CO2 plasma modelling is not needed for that.
- Round all electrode edges in the CAD model before a breakdown check, or the peak field will rise without limit as the mesh is refined.

### Gaps
- No open-source, measured validation of a CT tube focal spot was found.
- WarpX thermionic emission support was not confirmed in the part of the documentation read.
- Strike voltage and running current of 40 W class glass tubes: no manufacturer source found.

## 7. Mesh sizes, runtimes and what fits the hardware

### Takeaway
2-D motor work is easy on a 6-core laptop with 32 GB RAM. 3-D nonlinear runs of about 1 to 3 million unknowns fit in memory, but a full rotating 3-D transient is an overnight-to-days job. The V100 can speed up linear solves, but no published open-source rotating-machine result on it was found.

### Cited Findings

| Case | Size | Time | Source |
|---|---|---|---|
| 2-D induction machine, Elmer, thousands of steps | 24,481 triangles | 225.1 s on 1 process, 63.5 s on 4, 34.1 s on 8 | [PRACE](https://prace-ri.eu/wp-content/uploads/wp99.pdf) |
| 2-D IPM motor co-simulation, one electrical period | not read | 8 min | [NVH comparison](https://zenodo.org/records/7067220/files/06_ComparativestudybetweenPMSMmodelsusedforNVHsystem-levelsimulation-NCR-2-6.pdf) |
| 3-D PM motor, linear steel, FEniCSx, 6 time steps | 83,856 unknowns | 19 s on 1 process (Ansys Maxwell with 45,871 unknowns: 59 s) | [McDonagh 2022](https://uhra.herts.ac.uk/id/eprint/9697/1/1-s2.0-S0168874X22000312-main.pdf) |
| Same, largest mesh | 8.36 M cells, 5.70 M unknowns | 198× speed-up on 512 processes; up to 671 MB per process on 68 processes | [McDonagh 2022](https://uhra.herts.ac.uk/id/eprint/9697/1/1-s2.0-S0168874X22000312-main.pdf) |
| 3-D hybrid stepper, one rotor position (2012) | 3.2 M tetrahedra | over 29.5 h | [cited by Craiu 2025](https://journal.iem.pub.ro/rrst-ee/article/download/1366/554/12804) |

- MFEM on one V100, Helmholtz problem with 7.19 M unknowns: the same algorithm took 181 s on one Power 9 CPU core. Peak operator throughput on the V100 was 1.6e9 unknowns per second — [Pazner 2022](https://arxiv.org/pdf/2210.12253)
- The same paper solved a magnetic diffusion (curl-curl) problem on 320 V100 GPUs in 26 s — [Pazner 2022](https://arxiv.org/pdf/2210.12253)

### Inferences
- Memory (own calculation from the FEniCSx figures): about 0.67 GB per 84,000 unknowns with an iterative solver. 32 GB RAM then holds roughly 3 to 3.5 million unknowns; the 5.7 M mesh needs about 45 GB and does not fit. Direct solvers fit far less in 3-D; the same paper reports 92 % less memory for its iterative solver on the largest mesh.
- Practical plan for the machine (own judgement, times not measured):

| Work | Where | Rough size |
|---|---|---|
| 2-D static table sweep | 6 CPU cores, one case per core | 20,000 to 50,000 elements, minutes to hours |
| 2-D transient with PWM steps | CPU | 10,000 steps, minutes to an hour |
| 3-D static stepper, quarter or half model | CPU, or V100 through AMGX | 0.5 to 2 M unknowns, minutes to hours per position |
| 3-D transient with rotation | CPU, overnight or longer | up to about 1 M unknowns |
| Cable or enclosure FDTD | gprMax on the V100; openEMS on the CPU | tens of millions of cells |

- For tables, running many independent small cases in parallel beats parallelising one case.
- Low-order nonlinear motor models gain less from a GPU than the high-order MFEM figures suggest: assembly, mortar coupling and Newton steps also cost time.

### Gaps
- No published timing for Elmer 3-D rotating machines on a laptop-class CPU, or with AMGX on a V100, was found. Both need an own measurement before promising run times.
