# CFD, conjugate heat transfer, thermal process and structural solvers for desktop machines (web research, 25 December 2026)

Conventions. "Computed" = arithmetic by the researcher from the cited number. "Estimate" = extrapolation, not a published measurement. "Snippet only" = seen in a search summary, page not read in full. No solver was installed or run. Dates are taken from project repositories on 25 December 2026.

## Which solver for which machine? (recommendation)

### Takeaway
Use a small set of separate programs, not one: OpenFOAM (CPU, optionally AmgX on the V100) for air flow with conjugate heat transfer; CalculiX for stress, modes and warping; a toolpath-driven transient heat solver (adamantine is the nearest finished code, FEniCSx or Elmer the nearest build-your-own bases); and an openly licensed LBM (XLB, waLBerla, OpenLB) for fast GPU airflow. No ready-made, validated open solver was found for laser cutting of plywood; that part must be built and calibrated.

### Cited Findings
Published evidence behind each choice is in the sections below. Key facts:
- OpenFOAM's chtMultiRegionFoam was reported to be of comparable accuracy to the commercial code CFX on natural-convection cases; near-wall resolution and radiation both mattered (snippet only) — [CFD modelling of buoyancy driven flows](https://www.researchgate.net/publication/322569262_CFD_modelling_of_buoyancy_driven_flows_in_enclosures_relevance_to_nuclear_reactor_safety)
- adamantine is a thermomechanical simulator for additive manufacturing, built on deal.II, p4est, ArborX, Trilinos and Kokkos, with partial GPU support — [JOSS paper](https://theoj.org/joss-papers/joss.07017/10.21105.joss.07017.pdf); its beam scan path is read from a file in segment or event-series format — [repository](https://github.com/Rombur/adamantine)
- rheoTool (an OpenFOAM add-on) has been used for viscoelastic (Giesekus) nozzle flow of six printing polymers including PLA and ABS — [arXiv 2311.05158](https://ar5iv.labs.arxiv.org/html/2311.05158)
- For fans in tight installations, sliding mesh was more robust and more accurate than MRF in the transitional and radial regimes; MRF is sensitive to zone size (snippet only) — [Gullberg and Sengupta, SAE 2011-01-0652](https://saemobilus.sae.org/content/2011-01-0652)

### Inferences
| Machine and question | First choice | Fast or preview choice | Notes |
|---|---|---|---|
| 3-D printer: chamber air, electronics bay | OpenFOAM, buoyant conjugate heat transfer, k-omega SST, radiation on | XLB / waLBerla / OpenLB on GPU | Chamber speeds are low; buoyancy and radiation matter |
| 3-D printer: part-cooling jet | OpenFOAM k-omega SST or v2f, y+ about 1 at the part | Fixed h map (25 to 200 W/m2K, see validation) | Export h(x) to the part-temperature solver |
| 3-D printer: hotend heat | OpenFOAM CHT, or Elmer / CalculiX conduction with h | same | Small model, runs on CPU |
| 3-D printer: melt flow | OpenFOAM with Cross-WLF; rheoTool if viscoelastic pressure drop matters | Analytic pressure-drop model | Needs rheology data of the actual filament |
| 3-D printer: temperature history and warping | Element-activation heat solver fed by g-code or by the emulated stepper trace, then CalculiX or adamantine for stress | Voxel finite-difference solver on GPU (Warp, or own code) | Published codes are mostly ANSYS or ABAQUS |
| Laser cutter: kerf and char | Own voxel model: moving Gaussian source, Arrhenius wood to char to gas, element removal; write in Warp, FEniCSx or MOOSE | Calibrated energy-balance formula | No validated wood model found; plan a calibration cut |
| Laser cutter: air-assist jet | OpenFOAM compressible (rhoCentralFoam class); published nozzle jets exceed 400 m/s | same, 2-D axisymmetric | Incompressible LBM is unsuitable at this Mach number |
| Laser cutter: fume extraction | OpenFOAM incompressible plus passive scalar or particles | LBM LES | |
| CT scanner: gantry air and cooling | OpenFOAM: MRF for steady first pass, sliding mesh (AMI / NCC) for final | LBM with moving solids | Only patents found, no public validation |
| Robots: motor and electronics heat | Thermal network first; Elmer or OpenFOAM CHT to calibrate it | same | Elmer can couple to its own electromagnetic losses |
| Robots: stress, modes, fatigue | CalculiX (static, modal, harmonic), Code_Aster for fatigue | MFEM / JAX-FEM on GPU for large linear elastic models | Loads from the emulated joint torques |

- Coupling suggestion: exchange files or use preCICE between separate processes. preCICE 3.5.0 is current — [releases](https://github.com/precice/precice/releases) — and a CalculiX adapter exists — [calculix-adapter](https://github.com/precice/calculix-adapter/releases).
- Practical order of work: (1) printer part temperature from the toolpath, (2) chamber and fan CHT, (3) CalculiX modes and stress, (4) laser kerf, (5) CT gantry. The first has the best published validation, the last two the worst.

### Gaps
- No public, validated CFD study of a CT gantry was found; searches returned patents only, for example [US 7887237](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/7887237).
- SolidCraft's own solvers and interfaces were outside this scope and were not examined.
- Statements on what CalculiX, Code_Aster, Elmer and rhoCentralFoam can do, where no link is given, are general knowledge and were not checked on the web here.

## How do the CFD codes compare (physics, GPU state, precision, licence, maintenance)?

### Takeaway
OpenFOAM has the best physics fit, but its GPU support is still early or partial. The LBM codes are the ones that really use a V100. FluidX3D is the fastest, but its licence forbids commercial and military use, so it cannot be a component of a product.

### Cited Findings
**OpenFOAM, ESI/OpenCFD line (openfoam.com)**
- v2606 was released on 26 June 2026 — [release page](https://www.openfoam.com/news/main-news/openfoam-v2606)
- GPU offload is described with v2606, using C++17/20 `std::execution` as a compile-time option with an Umpire memory pool. The code sits on a development branch (`openfoam-ecse`), with integration intended for v2612. Named devices are NVIDIA GH100 and AMD MI300A. DIC, DILU and Gauss-Seidel must be avoided; many-patch cases run worse; the authors say results are far from the theoretical maximum. Speedups are given only as graphs — [v2606 infrastructure notes](https://www.openfoam.com/node/684)

**OpenFOAM, Foundation line (openfoam.org)**
- OpenFOAM 14 was released on 14 July 2026, GPLv3. Its page lists NCC mesh and thermal boundary-condition improvements and does not mention GPUs — [OpenFOAM 14](https://openfoam.org/version/14/)

**GPU add-ons for OpenFOAM**
- petsc4Foam / PETSc4FOAM offloads only the linear solve; matrix assembly stays on the CPU (snippet only) — [ICCFD11 paper 3803](https://www.iccfd.org/iccfd11/assets/pdf/papers/ICCFD11_Paper-3803.pdf). NVIDIA reported about 4 to 8 times faster pressure solves on a V100 against FOAM-GAMG, on a lid-driven cavity of 8 million cells, with the A100 1.6 times faster than the V100 — [NVIDIA 2020 slides](https://wiki.openfoam.com/images/a/a4/OpenFOAM_2020_NVIDIA_Martineau.pdf)
- AmgX v2.5.0 dates from December 2025 — [releases](https://github.com/NVIDIA/AMGX/releases). Its README shows building for architecture "70" (Volta) — [README](https://github.com/NVIDIA/AMGX)
- OGL (Ginkgo wrapper) is GPLv3, last tagged release 0.5.4 of June 2024, commits up to November 2026 — [OGL](https://github.com/hpsim/OGL)
- SPUMA (CINECA) is a full port based on OpenFOAM v2412, using managed memory and a memory pool, with AmgX or GAMG; tested on A100 and MI250X — [arXiv 2512.22215](https://arxiv.org/abs/2512.22215)
- brae (v0.5.1, December 2026, AGPL-3.0) is a single-GPU re-implementation of simpleFoam, pimpleFoam, rhoSimpleFoam, interFoam and experimental rhoCentralFoam. It requires Ampere or newer, so **a V100 is below its stated minimum**. Its speedups (3.7 to 15 times against 72 Grace cores on a GH200) are self-reported — [brae](https://github.com/simd-ai/brae)

**Other CFD codes**
| Code | Licence | Latest seen | GPU state | Source |
|---|---|---|---|---|
| SU2 | LGPL-2.1 | v8.6.0, 30 Oct 2026 | CUDA linear solver path (FGMRES, ILU, LU-SGS); release notes include an "Error on MPI+CUDA" change; new pressure-based incompressible solver | [releases](https://github.com/su2code/SU2/releases), [licence](https://github.com/su2code/SU2/blob/master/LICENSE.md) |
| NekRS | BSD-style text | v26.0, 27 Jan 2026 | Native GPU, spectral elements | [repo](https://github.com/Nek5000/nekRS) |
| Nek5000 | not checked | v19.0 (2019), commits to Oct 2026 | not checked | [repo](https://github.com/Nek5000/Nek5000) |
| PyFR | BSD-style text | v3.1, 13 Mar 2026 | not checked here | [repo](https://github.com/PyFR/PyFR) |
| code_saturne | GPL-2.0 | 9.2.0, 6 Jul 2026 | CUDA and HIP back ends, AmgX and HYPRE links, GPU particle module in unreleased 9.3 | [NEWS](https://github.com/code-saturne/code_saturne/blob/master/NEWS.md) |
| waLBerla | GPLv3 | not checked | Generated CPU and GPU kernels | [README](https://i10git.cs.fau.de/walberla/walberla) |
| OpenLB | "open source" (GPL not confirmed on the page read) | 1.9, 19 Dec 2025 | CUDA, initial AMD, preliminary Intel | [news](https://www.openlb.net/news/) |
| FluidX3D | custom, non-commercial | v3.9, 15 Nov 2026 | OpenCL, all vendors | [repo](https://github.com/ProjectPhysX/FluidX3D) |
| Lettuce | MIT | 0.3.0, 6 Oct 2026 | PyTorch; tested with CUDA 12.4, 12.6, 12.8, 13.0 | [repo](https://github.com/lettucecfd/lettuce) |
| XLB (Autodesk) | Apache-2.0 | v0.3.2, 20 Nov 2026 | JAX, Warp and Neon back ends | [repo](https://github.com/Autodesk/XLB) |
| NVIDIA Warp | Apache-2.0 | v1.20.1, 12 Dec 2026 | A GPU kernel language, not a finished CFD code | [repo](https://github.com/NVIDIA/warp) |
| PhysicsNeMo | Apache-2.0 | v2.3.0, 21 Nov 2026 | Machine-learned surrogates; Volta not in the GPU list | [repo](https://github.com/NVIDIA/physicsnemo), [requirements](https://docs.nvidia.com/physicsnemo/latest/getting-started/system_requirements.html) |
| AMReX | BSD-style text | 26.12, 1 Dec 2026 | Framework; needs an application on top | [repo](https://github.com/AMReX-Codes/amrex) |
| Palabos | not confirmed | not confirmed | not confirmed | [repo](https://gitlab.com/unigespc/palabos) |

- code_saturne couples to SYRTHES for conjugate heat transfer — [documentation](https://www.code-saturne.org/documentation/8.2/doxygen/src/advanced_conjugate_heat_transfer.html)
- OpenLB 1.7 lists thermal square-cavity and Rayleigh-Benard examples as GPU-ready (snippet only) — [OpenLB 1.7](https://www.openlb.net/news/openlb-release-1-7-available-for-download/)

**FluidX3D licence (read in full)** — [LICENSE.md](https://github.com/ProjectPhysX/FluidX3D/blob/master/LICENSE.md)
- Permitted: public research, education or personal use, alteration and free redistribution.
- Commercial use is not allowed. The ban covers any product or service for a fee whose value derives from the software, and names hosting and consulting or support fees.
- Military use is not allowed: no military research, no defence-industry purpose, no use inside a military institution.
- No training of AI models on the source code or any part of it.
- If binaries of an altered version, or data or results generated by it, are published, the altered source must be published too.

### Inferences
- The FluidX3D restriction is on use, not on linking. Running it as a separate process therefore does not remove the commercial, military or AI clauses. Offer it at most as an optional tool that the user installs and accepts personally.
- Simulation cases in FluidX3D are normally written in its C++ source, so a custom case may count as an "altered version". If so, publishing its results would require publishing that source. This is a reading of the text, not legal advice.
- XLB (Apache-2.0) and Lettuce (MIT) are the only LBM codes here that can be linked into a closed product without copyleft concerns. waLBerla (GPLv3) is safest as a separate process.
- The OpenFOAM community GPU work targets A100, H100, GH200 or MI-series cards. A V100 is best served today by AmgX offload of the pressure solve.

### Gaps
- Palabos: licence, latest version and GPU state not confirmed.
- Whether SPUMA has been built or tested on a V100 was not found. It uses CUDA and AmgX, so it may work, but this is unverified.
- SU2 and code_saturne GPU speedups were not found.

## How do the thermal, structural and additive codes compare?

### Takeaway
CalculiX is the simplest dependable choice for stress, modes and warping, and its PaStiX solver can use an NVIDIA GPU. Elmer, MOOSE, FEniCSx, deal.II and MFEM are all actively maintained; the choice depends on whether a ready program (Elmer, MOOSE) or a library is wanted.

### Cited Findings
| Code | Licence | Latest seen | GPU state | Source |
|---|---|---|---|---|
| CalculiX | GPL | 2.24, Nov 2026 | PaStiX: up to 4x on CPU, up to 8x with CUDA (author's claim) | [dhondt.de](https://www.dhondt.de/) |
| Code_Aster | GNU GPL since 2001 | 17.4, Jan 2026 (snippet only) | not found | [EDF brochure](https://www.edf.fr/sites/default/files/Lot%203/CHERCHEURS/Code_Aster/code_aster_brochure_presentation.pdf), [CSMA 2026 paper](https://csma2026.sciencesconf.org/689811/document) |
| Elmer | GPLv2 and LGPL v2.1 badges | 26.2.1, 29 Apr 2026 | not checked | [repo](https://github.com/ElmerCSC/elmerfem) |
| MFEM | BSD-3-Clause | v4.10, 1 Sep 2026 | not checked here | [repo](https://github.com/mfem/mfem) |
| FEniCSx (dolfinx) | LGPL-3.0 | v0.12.0, 11 Dec 2026 | not checked | [repo](https://github.com/FEniCS/dolfinx) |
| deal.II | see licence file | 9.8.0, Aug 2026 | not checked here | [repo](https://github.com/dealii/dealii) |
| MOOSE | LGPL-2.1 | 2026-09-25 | not checked | [repo](https://github.com/idaholab/moose) |
| JAX-FEM | GPL-3.0; authors ask commercial users to contact them | no tagged release seen; commits Dec 2026 | GPU, differentiable | [repo](https://github.com/deepmodeling/jax-fem) |
| adamantine | Apache-2.0 with LLVM exceptions | v1.1, 23 Jan 2026 | partial | [repo](https://github.com/adamantine-sim/adamantine) |

- The Code_Aster brochure lists fracture, damage, fatigue and collapse among its fields (snippet only) — [EDF brochure](https://www.edf.fr/sites/default/files/Lot%203/CHERCHEURS/Code_Aster/code_aster_brochure_presentation.pdf)
- An ORNL workshop deck of February 2026 says GPU thermoplasticity is in early development, limited to infinitesimal strain and simple material laws, with its open release still in progress (snippet only) — [ORNL deck](https://hpc4energyinnovation.llnl.gov/sites/hpc4energyinnovation/files/2026-03/DeWitt_ORNL_HPC4MDF_HPC4EI_Workshop_FEB2026.pdf)

### Inferences
- Licence consequence for a host application: GPL codes (OpenFOAM, CalculiX, Code_Aster, code_saturne, waLBerla, JAX-FEM, OGL) are usually kept as separate programs that exchange files. LGPL libraries (dolfinx, MOOSE, SU2) can be linked dynamically under conditions. BSD, MIT and Apache codes (MFEM, AMReX, NekRS, PyFR, XLB, Warp, Lettuce, adamantine) can be linked freely with notices. This is the common reading of these licences; the GNU FAQ was not successfully retrieved, and it is not legal advice.
- AGPL (brae) adds a source-offer duty when a modified version is used over a network.
- adamantine is written for metal powder and wire processes. Using it for polymer filament means checking its heat-source and material models first.
- A robot frame or printer gantry is a small problem (under about one million nodes), so the CPU version of CalculiX should be enough.

### Gaps
- GPU performance of MFEM, dolfinx, deal.II and MOOSE on a V100 was not found.
- Fatigue and modal functions of CalculiX and Code_Aster were not verified from their manuals.

## What performance is realistic on one V100 32 GB plus a 6-core laptop CPU with 32 GB RAM?

### Takeaway
LBM on the V100 is well documented: about 4,500 million cell updates per second (MLUPS) in single precision, with grids up to 710 cubed. Finite-volume CFD on this hardware is limited to a few million cells for steady runs on the CPU; the V100 figure for a full port is only an estimate.

### Cited Findings
**LBM on V100 (D3Q19)**
| Arithmetic / storage | V100 SXM2 32 GB | V100 PCIe 16 GB | Memory per cell | Largest cube in 32 GB |
|---|---|---|---|---|
| FP32 / FP32 | 4471 MLUPS | 5128 MLUPS | 93 bytes | 710³ |
| FP32 / FP16S | 8947 MLUPS | 10325 MLUPS | 55 bytes | 848³ |
| FP32 / FP16C | 7217 MLUPS | 7683 MLUPS | 55 bytes | 848³ |

Source: [FluidX3D README](https://github.com/ProjectPhysX/FluidX3D), v3.9. It gives 460³ as the 32 GB limit of a traditional FP64 LBM.
- Double precision on the V100 16 GB, in the 2022 benchmark table: FP64/FP64 2644, FP64/FP32 5151, FP32/FP32 5233, FP32/FP16S 9918, FP32/FP16C 6972 MLUPS. The V100S 32 GB row gives 2874, 5205, 5561, 9208, 6937 — [Lehmann et al., arXiv 2112.08926, Table 5](https://arxiv.org/pdf/2112.08926)
- waLBerla on one V100 in double precision: 1360 MLUPS (hydrodynamic) and 2660 MLUPS (phase-field) kernels of a two-phase model, as quoted by a third paper — [arXiv 2609.09160](https://arxiv.org/pdf/2609.09160)
- XLB's Warp back end reached about 95 % of FluidX3D's speed and about 8 times its own JAX back end, on one A100 (snippet only, developers' own test) — [NVIDIA blog](https://developer.nvidia.com/blog/autodesk-research-brings-warp-speed-to-computational-fluid-dynamics-on-nvidia-gh200)

**Finite volume**
- SPUMA on A100 64 GB, 65.3 million cells: 3.068 s per SIMPLE iteration on 2 GPUs, 1.748 s on 4. OpenFOAM v2412 on 200 Sapphire Rapids cores: 8.347 s — [arXiv 2512.22215, Table 13](https://arxiv.org/pdf/2512.22215)
- Computed from that table: 10.6 and 9.3 million cells per second per A100; about 39,000 cells per second per CPU core. The largest load run was 32.7 million cells per 64 GB A100.
- The paper states one A100 equals 200 to 300 of those cores, only above about 10 million cells per GPU; strong-scaling efficiency falls to 65 % near 8 million cells per GPU — [same paper](https://arxiv.org/abs/2512.22215)
- The OpenFOAM HPC Challenge defines FVOPS as cells times iterations divided by wall time. Best per node: 14 million on CPU, 58 million for a full GPU port, 36 million for selective-memory CPU optimisation — [arXiv 2603.27565](https://arxiv.org/pdf/2603.27565). The same paper elsewhere labels 629 and 737 million "per node"; these appear to be whole-run totals, so the paper is internally inconsistent.
- OpenFOAM speed on the motorBike case is mostly limited by memory bandwidth (snippet only) — [IBM](https://www.ibm.com/blog/running-openfoam-on-ibm-cloud/)

**Spectral elements**
- NekRS needs about 1.8 million grid points per GPU for 80 % strong-scaling efficiency on both V100 and A100; the A100 was 1.55 times faster than the V100 — [arXiv 2309.16381](https://arxiv.org/pdf/2309.16381)

### Inferences
Estimates for the target machine:
- **V100 with a full finite-volume port:** about 5 to 7 million cells per second per steady iteration, scaling the A100 value by the 1.55 factor and by the memory-bandwidth ratio. Memory limit about 16 million cells, half of what fitted in 64 GB. Not measured on a V100.
- **6-core laptop CPU:** about 0.2 to 0.3 million cells per second. A 2-million-cell steady case with 2000 iterations then takes about 4 to 6 hours. Memory should allow somewhat more than 10 million cells, but run time will limit first.
- **Offload of the pressure solve only:** total gain is bounded by the pressure share of run time, so expect perhaps 1.5 to 3 times over the laptop CPU, not 8 times. Unverified.
- **LBM chamber example** (0.5 m box, 1 m/s, lattice speed 0.1): 256³ (2 mm cells) runs at about 270 steps per second and needs 5,000 steps per simulated second, about 20 seconds of computing. At 710³ (0.7 mm) the V100 makes 12.5 steps per second and needs about 14,000 steps, about 19 minutes per simulated second. Heat transport adds memory and time to this.
- The FluidX3D V100 32 GB figure is lower than the 16 GB figure (76 % against 87 % of the roofline), so use the 32 GB row.

### Gaps
- No published full-port OpenFOAM benchmark on a V100 was found.
- No measured cells-per-second figure for a 6-core laptop was found.
- FluidX3D's extra memory for the thermal extension was not checked.

## Does current software still support the V100 (Volta)?

### Takeaway
Yes, but only through CUDA 12.x and the 580 driver branch. Verified: CUDA 13.0 removed Volta. Pin CUDA 12 and driver 580, and do not upgrade either.

### Cited Findings
- NVIDIA states that offline compilation and library support for Maxwell, Pascal and Volta "have been removed in CUDA Toolkit 13.0". The 12.x toolkits can still build for them — [CUDA Features Archive 13.4.2](https://docs.nvidia.com/cuda/archive/13.4.2/cuda-features-archive/index.html)
- The 580 driver series is the last to support Maxwell, Pascal and Volta — [Notebookcheck, quoting NVIDIA's Unix schedule](https://www.notebookcheck.net/Nvidia-confirms-upcoming-end-of-driver-support-for-GTX-700-900-and-10-series-GPUs.1048442.0.html), [Tom's Hardware](https://www.tomshardware.com/pc-components/gpu-drivers/nvidia-to-axe-maxwell-pascal-and-volta-gpus-with-end-of-driver-support-580-series-drivers-will-be-the-last-to-support-gtx-900-and-1000-cards). Security updates for 580 are said to run through 2028 (one source) — [Guru3D](https://www.guru3d.com/story/nvidia-ends-linux-driver-support-for-gtx-900-and-10-series-gpus/)
- NVIDIA Warp: the default PyPI wheels are now built with CUDA 13.4 and need Turing or newer. For a V100, use a `+cu12` wheel from GitHub Releases or build from source with CUDA 12. On Linux ARM the CUDA 12.9 builds also omit Volta — [Warp compatibility](https://nvidia.github.io/warp/latest/user_guide/compatibility.html). Older Warp pages describe PyPI wheels built with CUDA 12.9, so check the version being read.
- Lettuce was tested with both CUDA 12.x and 13.0 — [README](https://github.com/lettucecfd/lettuce)
- brae needs Ampere or newer — [README](https://github.com/simd-ai/brae)

### Inferences
- FluidX3D uses OpenCL from the driver, so CUDA 13 does not affect it; it depends only on the 580 driver.
- For XLB, install the CUDA 12 builds of Warp or JAX explicitly. A plain `pip install` will probably bring a build without V100 support.
- Tools that are "CUDA 13 recommended" will drop off over time. New GPU solver work should keep a CPU path or plan for a newer card.

### Gaps
- NVIDIA's own data-centre end-of-support date for the V100 was not found.
- Current JAX and PyTorch wheel support for Volta was not checked.

## What accuracy can be expected (precision, turbulence, mesh convergence)?

### Takeaway
Single precision is enough for almost all LBM work. The larger errors come from the turbulence model and the heat-transfer coefficient: for impinging jets, even good RANS models give Nusselt errors of tens of per cent.

### Cited Findings
**Precision**
- FP32 matched FP64 in nearly all LBM tests when DDF-shifting is used. Known exceptions are very low velocities and round-off that breaks symmetry. 16-bit storage gave growing errors in Poiseuille flow at larger radii — [Lehmann et al.](https://arxiv.org/html/2112.08926)
- A 2025 compressible Taylor-Green study found only half precision unsatisfactory (snippet only) — [arXiv 2505.20911](https://arxiv.org/pdf/2505.20911v1)

**Impinging jets: Nusselt errors by model** — [Zuckerman and Lior, Table III](https://www.engineering.upenn.edu/~lior/lior%20papers/Jet%20Impingement%20Heat%20Transfer%20Ch06-P020039.pdf)
| Model | Nusselt error | Cost |
|---|---|---|
| k-epsilon | 15 to 60 % | low |
| k-omega | at least 10 to 30 % | low to moderate |
| Realizable k-epsilon | 15 to 30 % | low |
| Reynolds stress | 25 to 100 % | moderate to high |
| SST | typically 20 to 40 % | low to moderate |
| v2f | 2 to 30 % | moderate |
| DNS / LES | good to excellent | extremely high |

The authors recommend v2f and SST as the best compromise, and say SST still needs a fine near-wall mesh.

**Wall treatment**
- Wall functions: first cell centre at y+ of about 30 to 300. Resolved wall: y+ of about 1 or less with about 10 to 20 layers. Check with the `yPlus` function object — [OpenFOAM 2606 documentation](https://doc.openfoam.com/2606/tools/processing/models/turbulence/ras/wall-functions/)

**Mesh convergence**
- Use at least three grids, refinement ratio above about 1.3, and GCI = 1.25 ea / (r^p - 1) with the observed order p; the factor is 3 for only two grids — [GCI guide](https://volupe.com/support/grid-convergence-index-calculator/), [uncertainty summary](https://crumsey.github.io/turbmodels/Papers/uncertainty_summary.pdf) (snippets only)

**Validation cases found**
- Enclosures: the De Vahl Davis (1983) heated cavity, used for OpenFOAM set-ups — [example repository](https://github.com/martinmat13/OpenFOAM-Differentially-Heated-Cavity)
- Printer cooling coefficient: about 25 W/m2K with the fan off and about 200 W/m2K at 100 % fan (up to 26.7 m/s air), fitted with a thermocouple in a PEEK bead at 50 °C chamber — [arXiv 2109.04506](https://arxiv.org/pdf/2109.04506)
- Natural convection around FFF parts: h = 25 W/m2K, with local air temperature of about 56 °C at the sides and 27 °C on top above a 60 °C bed, gave a good match — [arXiv 2305.04307](https://arxiv.org/pdf/2305.04307)
- Melt deposition: a fully resolved filament study showed grid convergence of contact area and temperature on four grids, from 60x30x18 to 240x120x72 — [arXiv 1711.05940](https://arxiv.org/pdf/1711.05940)

### Inferences
- Wall functions are a poor choice for part-cooling jets: the flow is transitional and stagnating, which does not match the log-law assumption. Mesh the part surface to y+ of about 1.
- Local air temperature matters as much as h. The chamber CFD should pass both to the part-temperature solver.
- Use FP32 for LBM air flow. Use FP64 for finite-volume pressure solves, for stress analysis and for slow buoyant flow.
- A sensible acceptance target for the first release: 20 to 30 % on local h, 5 to 10 % on part temperature away from the bed and nozzle.

### Gaps
- The text of ASME V&V 20 was not accessible; the GCI procedure above comes from secondary sources.
- No CFD study of a printer part-cooling fan with a measured local h map was found.

## What has been published on g-code-driven printing and laser cutting of wood, with errors and material data?

### Takeaway
G-code-driven thermal simulation of printing is established, with temperature errors of about 5 % in good conditions but up to 40 °C right after deposition. Warping errors range from 4 to 15 % in one small-part study. For laser cutting of wood, no moving-source thermal model with a kerf or char error against measurement was found.

### Cited Findings
**Printing: temperature**
- PLA block on a Prusa i3 MK3, thermocouples at three heights, element activation with adaptive coarsening: very good agreement at mid-height, about 5 % deviation near the top, slight underestimation near the bed. Coarsening cut computing time to about one fifth. The activation temperature had to be set well below the nozzle temperature — [arXiv 2305.03455](https://arxiv.org/pdf/2305.03455)
- Open-source FEM framework with a custom g-code emulator, no manual preprocessing. The abstract claims "excellent agreement" with measurements but gives no error number — [Vorisek et al., Rapid Prototyping Journal](https://www.emerald.com/rpj/article-abstract/32/1/24/1300763/Predicting-thermal-field-evolution-in-fused?redirectedFrom=fulltext)
- A small open project runs transient thermal FEM from g-code, including arcs and temperatures; validation status not checked — [3D_printing_simulation](https://github.com/WhatAPity171/3D_printing_simulation)

**Printing: warping**
- ABS, g-code to ANSYS birth-death elements, maximum displacement simulated against measured: 0.0427 / 0.05 mm (14.6 %), 0.0438 / 0.04 mm (9.5 %), 0.0479 / 0.05 mm (4.2 %). No measured temperatures — [Materials 19, 1200](https://www.mdpi.com/1996-1944/19/6/1200)
- Large-format ABS with 20 % glass fibre, g-code to ANSYS: RMS deviation from 3-D scans 0.93 to 1.25 mm. Soon after deposition the model read 130 °C where the sensor read 90 °C; the authors blame a constant h (10 W/m2K) that ignores temperature-dependent radiation — [JMMP 10, 497](https://www.mdpi.com/2504-4494/10/11/497)
- Polypropylene: measured warpage of 0.38 to 0.87 mm was extrapolated to 0.022 to 0.051 mm before comparison with a simulation giving about 0.024 mm. The model barely reacted to print speed — [Watanabe et al. 2016](https://utw10945.utweb.utexas.edu/sites/default/files/2016/195-Watanabe.pdf)

**Laser and wood**
- Cherry wood, CO2 laser, 45 W at 24 mm/s: measured kerf 0.391 mm with air and 0.352 mm with helium at 0.10 MPa; depth 3.05 and 3.16 mm. The COMSOL model covers only the gas jet (RNG k-epsilon, up to 436 m/s for air), and the authors say it is not quantitatively validated. y+ and mesh independence are not reported — [Processes 14, 3326](https://www.mdpi.com/2227-9717/14/20/3326)
- Pine, ANSYS surface-source ablation model, 11 power densities: the model always overpredicted depth. Computed from its table: 13 to 30 % too deep, 20 % on average. This was a pulsed YAG laser, not CO2, and the depth unit is missing in the table — [Chem. Eng. Trans. 51](https://www.aidic.it/cet/16/51/199.pdf)
- CFRP, 3-D FE laser cutting: good temperature match, ablation overestimated, attributed to mesh resolution (snippet only) — [Polymers 15, 3851](https://doi.org/10.3390/polym15183851)
- Regression models of kerf exist for 3 to 9 mm plywood, but they are fits and not physics (snippet only) — [DCU study](https://doras.dcu.ie/18196/1/NEW-Evalaution_and_optimization_of_Laser_Cutting_Parameters_for_Plywood_materials.pdf)
- Single-pulse CO2 incision depth: about 33 mm in European redwood and 25 mm in beech, a possible calibration case (snippet only) — [Nath et al. 2020](https://pureportal.coventry.ac.uk/en/publications/co2-laser-interactions-with-wood-tissues-during-single-pulse-lase/)

**Material data**
| Material | Density kg/m3 | cp J/kgK | k W/mK | Other | Source |
|---|---|---|---|---|---|
| PLA | 1240 | 1800 | 0.13 | maker's data (Fillamentum) | [arXiv 2305.03455](https://arxiv.org/pdf/2305.03455) |
| ABS + 20 % glass fibre | - | - | - | Tg 110 °C; expansion 26 / 64 / 108 µm/mK in three directions; E 6.41 and 2.20 GPa | [JMMP 10, 497](https://www.mdpi.com/2504-4494/10/11/497) |
| ABS (decomposition) | - | - | - | Ea 218 kJ/mol, ln A 32.5, peak loss at 705 K | [NIST review](https://tsapps.nist.gov/publication/get_pdf.cfm?pub_id=934453) |
| Plywood (literature) | 530 | 103 + 3.90 T (T in K) | 0.12 | Ea 116 kJ/mol, ln A 17.1, char yield 0.21, peak loss at 610 K | [NIST review](https://tsapps.nist.gov/publication/get_pdf.cfm?pub_id=934453) |
| Plywood (3-step fit) | 580 | 1600 | 0.18 | emissivity 0.76 | [Fateh et al. 2014](https://publications.iafss.org/publications/fss/11/208) |
| Plywood char (3-step fit) | 113 | 1260 | 0.03 | emissivity 0.98 | [Fateh et al. 2014](https://publications.iafss.org/publications/fss/11/208) |

- The Fateh values were fitted at 30 kW/m2 and checked at 50 kW/m2. Mass loss and front temperature were predicted well, back-face temperature was not. A five-step mechanism predicted mass loss better than the three-step one — [Fateh et al.](https://publications.iafss.org/publications/fss/11/208)

### Inferences
- Laser cutting heats wood orders of magnitude faster than a cone calorimeter, so the plywood kinetics above are a starting point only. Expect to fit an effective absorptivity and heat of removal to test cuts at several speeds.
- A first kerf model that lands within 20 to 30 % of measured depth would match the published state for wood.
- The emulated firmware gives something the cited studies lack: the real motion with acceleration, fan and heater states, rather than nominal g-code speed. That should help most in corners and short layers, where cooling time matters. This benefit is reasoned, not shown in a source.
- A constant h is the main known weakness in the printing studies. Taking h and air temperature from CFD, and adding radiation, addresses it directly.

### Gaps
- No measured 10.6 µm absorptivity or heat of ablation for plywood was found; sources say only that wood absorbs this wavelength strongly.
- No complete table was found for plain ABS (temperature-dependent k, cp, expansion), nor expansion and Tg for PLA. The Materials 19, 1200 paper has an ABS table that could not be extracted.
- No PLA warping study with a percentage error was found.
- No quantitative char-depth validation for laser-cut wood was found.
- Plywood glue layers and moisture were not covered by any model found.
