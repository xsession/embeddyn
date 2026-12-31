# CT subsystem: high-voltage generator to raw projection data

Conventions. "Cited Findings" were read in the named source, except those marked [snippet]: these come from a search-engine extract of that source and were not opened in full. "Inferences" holds textbook equations (no source opened for them), own arithmetic and design conclusions. Research date 2026-12-31. No software was run and no data set was downloaded.

## 1. X-ray source: tube, HV generator, spectrum, filters, collimator

### Takeaway
A firmware-facing source model needs four coupled states: kV (inverter + HV tank + cable capacitance), filament temperature/mA, anode heat and rotation, and focal-spot position/collimator. Topology, spit behaviour and thermal focal-spot tracking are documented in patents; exact kV ripple, cable capacitance and filament constants of commercial CT systems were not found and must be parameters. SpekPy (MIT, 2.5.4, March 2026) is the best-supported open spectrum source.

### Cited Findings

**HV generator**
- Documented CT topology: an H-bridge inverter on the stationary side, a series LC resonant circuit per bridge output, AC through the slip ring, then a rotating HV tank (transformer + rectifier/filter) giving up to about 160 kV. Embodiment about 30 kHz (claims 20 kHz to 1 MHz), about 300 VAC on the slip ring; the prior art sent about 650 VDC over the ring to a rotating inverter. Slip-ring inductance 0.2-0.6 mH depending on rotational position. The stationary inverter would make room for 150-200 kW generators. — [US6975698B2](https://patents.google.com/patent/US6975698B2/en)
- kV rise time is limited by HV capacitance, tube current, inverter power and dynamic response. kV fall time depends on mA discharging the capacitance: larger mA, faster fall. [snippet] — [US9160325](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/9160325), [US7826587](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/7826587) (the extract did not tie each sentence to one patent of this family)
- Fast-kVp dual-energy scans alternate for example 80 kVp and 140 kVp on odd/even acquisition periods; one modular design targets transitions of about 10 µs or less. [snippet] — [WO2014116682A1](https://patents.google.com/patent/WO2014116682A1/en)
- Tube spit (arc): the generator cuts power and restores it after about 1 ms. No photons are emitted, so those views are invalid. Detection: measured kV < threshold x prescribed kV (the mA waveform can also be used). Correction: linear or higher-order interpolation between the last good and next good view, only if the corrupted-view count is below a limit; otherwise warn the operator. Spit frequency and size can be logged as an end-of-life indicator. — [US7114850B2](https://patents.google.com/patent/US7114850B2/en)
- Alternative: correct the low-kV data recorded during the arc instead of discarding it; a thesis reports this can save up to 30 % of the data otherwise lost [snippet; the extract dropped the unit, "30 of data"]. — [Cleveland State University thesis](https://engagedscholarship.csuohio.edu/etdarchive/253)

**Filament and mA**
- Child's law (space charge) and Richardson's law (temperature-limited emission) together link kV and mA at a given filament temperature; conventional control regulates filament current, newer work controls an estimated filament temperature. [snippet] — [Applied Sciences 11(22):10588](https://www.mdpi.com/2076-3417/11/22/10588)
- The filament heating time constant is not constant: it changes with boost and steady-state current, and a four-coefficient expression is proposed. [snippet] — [US7079622](https://patents.google.com/patent/US7079622)

**Anode and heat**
- Over 99 % of the beam energy becomes heat; rotating anodes reach 9,000-11,000 rpm. [snippet; attributed only to the patent result set] — [patent search result, US10420518 family](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/10420518) (attribution uncertain)
- Conventional rotating anode: heat is stored in the disk and radiated through vacuum. Rotating-envelope tube (Straton): only convective cooling, 4.8 MHU/min, which makes large anode heat storage unnecessary. — [Schardt et al., Med Phys 2004, INIS record](https://inis.iaea.org/records/3bs55-sa830)
- Heat unit: 1 HU = 0.707 J for full-wave rectified single phase — [Wikipedia, X-ray tube](https://en.wikipedia.org/wiki/X-ray_tube). Multiplier on kVp x mA x s: 1.35 for 6-pulse and 1.41 for 12-pulse — [US Army training text](https://armymedical.tpub.com/backup/md0950/md09500101.htm); course texts give 1.40-1.45 for high frequency (sources disagree).
- A tube load calculator separates the focal-spot temperature from the average focal-track temperature. [snippet] — [US6377657](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/6377657)

**Focal spot motion, flying focal spot, collimator**
- Heating of anode, stem and bearings moves the focal spot along z and can move the beam off the detector. An estimator turns modelled anode and bearing temperatures into a z position with two expansion coefficients; a closed loop repositions the collimator once per revolution or every 1-5 s from the beam position measured on the detector, and corrects the temperature estimate. No mm values given. — [US8331529B2](https://patents.google.com/patent/US8331529B2/en)
- z-flying focal spot, 64-slice scanner: 40-row detector, central 32 rows x 0.6 mm; the spot alternates between two z positions at each reading, giving 64 overlapping 0.6 mm slices with 0.3 mm sampling at isocentre, and reduces spiral "windmill" artefacts. [snippet] — [Eur Radiol 2005](https://link.springer.com/article/10.1007/s00330-005-0118-9), [Flohr et al., OSTI](https://www.osti.gov/biblio/20726267). The comparison used 2320 versus 1160 readings per rotation. [snippet] — [RSNA 2004](https://archive.rsna.org/2004/4405954.html)
- Open projection data encode this per view: modes FFSNONE, FFSZ, FFSXY, FFSXYZ plus angular, axial and radial source shifts — [LDCT data paper, PMC7985836](https://pmc.ncbi.nlm.nih.gov/articles/PMC7985836)

**Spectrum tools**

| Tool | Version, date | Licence | Notes |
|---|---|---|---|
| SpekPy | 2.5.4, 2026-03-31 ([PyPI](https://pypi.org/project/spekpy/)) | MIT | W 10-500 kV, Mo/Rh 20-50 kV, heel effect and off-axis spectra [snippet] ([wiki](https://bitbucket.org/spekpy/spekpy_release/wiki/Further%20information)); v2 paper doi 10.1002/mp.14945 |
| xpecgen | 1.3.1, 2026-06-21 ([PyPI](https://pypi.org/project/xpecgen/)) | GPLv3 | Python |
| XCIST built-in | see section 3 | BSD-3 | 7 precalculated spectra (80-140 kV in 10 kV steps, 7° take-off) plus a model for 80-140 kV and 5-9° ([XCIST paper, PMC10151073](https://pmc.ncbi.nlm.nih.gov/articles/PMC10151073)) |
| XrayPhysics | version not verified | not verified | companion of LEAP ([repo](https://github.com/kylechampley/XrayPhysics)) and, since gVXR 2.1.0, of gVXR [snippet] ([CCPi](https://www.ccpi.ac.uk/news/gvxr-2-1-0-release/)) |

- XCIST ships large, medium and small bowtie files and a flat-filter list; defaults are the large bowtie, 3 mm Al, 7° target angle, 1.0 x 1.0 mm Gaussian focal spot. — [Protocol_Default.cfg](https://github.com/xcist/main/blob/master/gecatsim/cfg/Protocol_Default.cfg), [Scanner_Default.cfg](https://github.com/xcist/main/blob/master/gecatsim/cfg/Scanner_Default.cfg)

### Inferences
Minimal ODE/algebraic model (standard physics, uncited):
- kV: `C_hv dV/dt = I_rect(f_sw, phase, V) - I_tube - V/R_div`. Ripple: `dV ~ I_tube/(2 f_sw C_hv)` for a full-wave rectifier. Fall after inverter stop: `dt = C_hv dV / I_tube`. Example with an ASSUMED C_hv = 1 nF: 60 kV fall at 400 mA takes 150 µs, i.e. about one view. Hence mA must feed back into kV.
- Emission: `I = min(A T^2 exp(-W/kT), P V^1.5)` smoothed; W about 4.5 eV for tungsten. Filament: `m c dT/dt = I_f^2 R(T) - eps sigma A (T^4 - T_a^4)`. This gives a slow asymmetric mA (heats actively, cools by radiation) and justifies a space-charge feed-forward table mA(I_f, kV).
- Anode: `C_a dT_a/dt = kV x mA - eps sigma A (T_a^4 - T_h^4) - h(T_a - T_oil)`; housing/oil as a second node. For a rotating-envelope tube use a large linear h and small C_a. Focal-track rise over one pass scales as `P sqrt(t_dwell)/(area)` (Müller-Oosterkamp).
- Check: 4.8 MHU/min x 0.707 J/HU = 57 kW continuous cooling; 7 MHU stores about 4.9 MJ. One search summary claimed 1 HU = 1.35 J: this is WRONG, 1.35 is the HU multiplier for kVp x mAs, not a joule factor.
- Rotor: `J dw/dt = T_motor - T_drag`; interlock "rotor at speed" and "filament preheated" before kV enable.
- Heel effect: use SpekPy off-axis spectra per detector row (path in target `d/tan(alpha)` style self-absorption), tabulated on a (kV, row) grid.
- Bowtie: per channel thickness t(gamma) and `N(E,gamma) = N0(E) exp(-mu(E) t(gamma)/cos)`.
- Collimator: blade edges projected from the instantaneous focal spot give penumbra; a z shift of the spot by dz moves the beam on the detector by `-dz (SDD - SCD)/SCD`, SCD = source-to-collimator distance.
- Practical: precompute SpekPy spectra every 1-2 kV on one FIXED energy grid and interpolate at the measured kV; scale by measured mAs of that view.

### Gaps
- No source found with commercial CT kV ripple %, HV capacitance, kV rise time in normal scans, filament time constant in ms, or rotor start time.
- No quantitative figure for thermal z drift (mm).
- TASMIP/TASMICS licence and current distribution were not checked. NIST XCOM/XAAMDI were not opened; XCIST uses Geant4 cross-sections instead.

## 2. Detector, DAS, grid, slip ring

### Takeaway
Energy-integrating detectors can be modelled by absorption, gain, two-exponential lag, crosstalk, Gaussian electronic noise and a 24-bit charge ADC. Real ADC parts integrate 44-50 µs or longer, compatible with all view rates below about 20 kHz. Lag amplitudes for GOS are the main missing numbers.

### Cited Findings

**ADC parts**

| Part | Channels/bits | Fastest integration | Full scale / noise | Power | Status |
|---|---|---|---|---|---|
| TI DDC3256 (June 2023) | 256 / 24 | 50 µs (20 kSPS) | up to 320 pC; 0.26 fC rms at 320 pC with 20 pF input; INL ±0.025 % of reading ±1 ppm FSR; 1 µA max input | 1.2 mW/ch | [data sheet](https://www.ti.com/lit/gpn/ddc3256) |
| TI DDC2256A | 256 / 24 | 58.8 µs to 100 ms [snippet] | not read | not read | TI lists a newer version ([TI](https://www.ti.com/product/ddc2256a)) |
| ADI ADAS1135 | 256 / 24 | 44.2 µs (22.6 kSPS, 20-bit) [snippet] | not found | 2.3 mW/ch | recommended for new designs ([ADI](https://analog.com/en/products/adas1135.html)) |
| ADI ADAS1131 | 256 / 24 | 86 µs (11.656 kSPS, 20-bit) [snippet] | not found | 3 mW/ch | not recommended for new designs ([ADI](https://analog.com/en/products/adas1131.html)) |

- The DDC3256 has one integrator set per input, a CONV input that times integration, on-chip reference buffer, and a single LVDS pair for data out: firmware-visible signals are MCLK, CONV and SCLK. — [DDC3256 data sheet](https://www.ti.com/lit/gpn/ddc3256)

**Scintillator**
- GOS (Gd2O2S:Pr,Ce) is the usual CT ceramic: high light yield and absorption but afterglow; about 40,000 photons/MeV according to one patent. A second patent puts it near 16,000 photons/MeV and cites as CT benchmark a drop of four orders of magnitude within 3 ms. [snippets; light-yield values conflict] — [US9322935](https://patentimages.storage.googleapis.com/ce/98/47/ba1c7bf8e21431/US9322935.pdf), [US6967330](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/6967330) (which patent holds which value was not verified)
- Solid-state detector decay is multi-exponential: the primary component is of the order of 1 ms (older ceramic), others up to several hundred ms; tail can last 600 ms or more. Compensation subtracts `Z_i(t) = alpha X_i(t) + psi` (standard response + dynamic offset; optional linear thermal drift). — [US5331682A](https://patents.google.com/patent/US5331682A/en)
- The GE HiLight detector was fully characterised by time constants and relative strengths, and a recursive filter restored resolution and removed ring-band artefacts [abstract only, values not obtained]. — [Hsieh et al., doi 10.1109/42.887840](https://scilit.com/publications/33cc83ffd0afa8aaa7181975d0c17770)

**Ready-made detector model (XCIST source code)**
- Order per sub-view: prefilter and absorption `1 - exp(-mu d/cos beta)` -> x-ray crosstalk -> Poisson noise per energy bin -> energy weighting -> lag -> accumulate sub-views -> optical crosstalk -> DAS. — [Detection_EI.py](https://github.com/xcist/main/blob/master/gecatsim/pyfiles/Detection_EI.py)
- DAS: signal x detectionGain (scalar or one per row) + Gaussian noise eNoise. — [Detection_DAS.py](https://github.com/xcist/main/blob/master/gecatsim/pyfiles/Detection_DAS.py)
- Lag: two exponentials (lag_taus in ms, lag_alphas) with recursive memory states, air scan starting in steady state. No default values in the default configuration (lagCallback empty). — [Detection_Lag.py](https://github.com/xcist/main/blob/master/gecatsim/pyfiles/Detection_Lag.py), [Physics_Default.cfg](https://github.com/xcist/main/blob/master/gecatsim/cfg/Physics_Default.cfg)
- Default detector: 900 columns x 16 rows, 1.0 x 1.0 mm cells, SID 540 mm, SDD 950 mm, column offset 0.25, "Lumex" 3 mm, 17 electrons/keV, fill factor 0.9 x 0.9, electronic noise 3500 e- rms. — [Scanner_Default.cfg](https://github.com/xcist/main/blob/master/gecatsim/cfg/Scanner_Default.cfg)

**Scatter and grid**
- 160 mm aperture, 35 cm water: a 2D grid cut scatter-to-primary ratio (SPR) by 59-68 % and cupping by up to 80 %; scanners up to 40 mm coverage usually use 1D grids. [snippet] — [Wide-cone grid evaluation, SPIE 2014](https://scholarsmine.mst.edu/nuclear_facwork/604)
- 2D grid in cone-beam CT: ratio 8 gives SPR below about 0.4, ratio 16 below about 0.2 in water-like phantoms. [snippet] — [arXiv 2008.12861](https://arxiv.org/pdf/2008.12861)
- XCIST convolution scatter gives roughly 15 % SPR for 35 cm water, 120 kVp, 40 mm beam (code comment). — [Scatter_ConvolutionModel.py](https://github.com/xcist/main/blob/master/gecatsim/pyfiles/Scatter_ConvolutionModel.py)

**Photon counting**
- NAEOTOM Alpha (2021): dual source, two CdTe detectors, 144 x 0.4 mm collimation, 4 thresholds combined into 2 for routine use; 0.2 mm mode. [snippet] — [review, PMC10259209](https://pmc.ncbi.nlm.nih.gov/articles/PMC10259209)
- Required count rates in attenuated beam parts 3-50 Mcps/mm² [snippet] — [Taguchi & Iwanczyk 2013, PMC3786515](https://pmc.ncbi.nlm.nih.gov/articles/PMC3786515). Unattenuated flux up to a few hundred million photons/s/mm² [snippet] — [TU Delft](https://repository.tudelft.nl/file/File_64e0292d-f687-488d-883e-9f47661ba3c7?preview=1). The nonparalysable pile-up model matched measured rates with COV 2.5 % up to 60 % dead-time loss [snippet] — [Taguchi et al., PMC3045417](https://pmc.ncbi.nlm.nih.gov/articles/PMC3045417) (paper attribution within this group not verified)

**Slip-ring data**
- Example: 100 rows x 1000 channels x 2 bytes x 3000 views/s = 600 MB/s, at least 6 Gbps with 8b/10b coding. [snippet] — [US9143792](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/9143792)
- 256-1024 row detectors generate 20-80 Gbps, while one slip-ring link gives about 2.5 Gbps, hence on-gantry compression and storage. [snippet] — [US8151022](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/8151022)

### Inferences
- 0.26 fC = 1,620 electrons rms; 320 pC / 0.26 fC = 1.2e6, about 20.2 effective bits. With 17 e-/keV one 60 keV photon gives 1,020 electrons, so XCIST's 3500 e- equals about 3.4 photons and full scale is about 2.0 million 60 keV photons per view.
- Signal: `S = g sum_E E N(E) eta(E)`; compound-Poisson variance `sigma^2 = g^2 sum E^2 N eta + sigma_e^2`. Electronic noise matters only for heavily attenuated rays (tens of photons or fewer).
- Counting: nonparalysable `m = n/(1 + n tau)`, paralysable `m = n exp(-n tau)`.
- At view times of 140-600 µs, a millisecond component spreads over several views (azimuthal blur), while 100 ms tails give shading and bands.
- 2-byte samples are an assumption; vendors use pseudo-log or floating formats to carry 20 bits.
- Suggested lag starting values must be labelled placeholders until the Hsieh paper is read.

### Gaps
- Measured GOS (Pr,Ce) lag constants and amplitudes; crosstalk % for real arrays; ADAS noise. Garnet (GEMSTONE) data not found.
- A 64-slice study snippet gave SPR 219.9 at 80 kVp and 39.9 at 140 kVp in 21.5 cm water ([PMC3097788](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC3097788/)). Units are unclear and the values look implausible as ratios: do not use without reading the paper.

## 3. Software that simulates CT data

### Takeaway
XCIST/CatSim (BSD-3, Python/C++) is the best match: full source-to-raw chain, and its view loop calls replaceable Python functions for trajectory, spectrum and detection, so measured angle, table position, kV and mA can be injected per view. gVXR (BSD-3) or a GPU ray tracer (TIGRE, LEAP, ASTRA) covers interactive speed; Monte Carlo (MC-GPU, GGEMS, GATE 10) should only precompute scatter and validate.

### Cited Findings

| Tool | Latest version seen | Licence | Language / GPU | Physics | Per-view control |
|---|---|---|---|---|---|
| XCIST (gecatsim) | [PyPI](https://pypi.org/project/gecatsim/) 1.6.9, 2026-03-27; GitHub "latest release" still v1.0.0, 2023-12-19; last push 2026-05-05 | [BSD-3](https://github.com/xcist/main) | Python + C/C++, CPU cores; no GPU seen | polychromatic, focal spot, bowtie, convolution scatter, quantum/electronic noise, crosstalk, lag, photon counting | yes, via callbacks (below) |
| gVXR | [PyPI](https://pypi.org/project/gvxr/) 2.1.1, 2026-11-06 | BSD-3 | C++/GLSL, any GPU vendor or CPU; Python, C#, Java... | polychromatic Beer-Lambert on meshes, focal spot, scintillator, PSF, Poisson noise, energy integrating or counting; NO scatter; flat or linear detector | [arbitrary trajectories](https://gvirtualxray.sourceforge.io/) |
| GATE 10 (opengate) | [10.1.2](https://github.com/OpenGATE/opengate), 2026-11-10 | LGPL-3.0 | Python on Geant4 11.4.3, CPU; full scatter | full Monte Carlo, time-dependent; also PET and SPECT | time-dependent geometry; slow |
| MC-GPU v1.3 | [released 2012](https://github.com/DIDSR/MCGPU) (repo touched 2026-07) | public domain (US FDA) | CUDA/C; known build problems with current CUDA | photon MC in voxels, PENELOPE 2006 physics | input file with CT trajectory |
| GGEMS | [1.3.1](https://github.com/GGEMS/ggems), 2026-10-23 | GPL-3.0 | C++/Python, OpenCL (NVIDIA, AMD), no CUDA needed | photon MC from Geant4, flat or curved CT detectors, primary + scatter; hits only, no electronics | Python API |
| ASTRA | [2.6.0](https://github.com/astra-toolbox/astra-toolbox), 2026-12-18 | GPL-3.0 | C++/CUDA, Python, MATLAB | line integrals only | one 12-value vector per view ([docs](https://astra-toolbox.com/docs/geom3d.html)) |
| TIGRE | [3.4.0](https://github.com/CERN/TIGRE), 2026-12-14 (PyPI "pytigre" 0.1.8 of 2019 is stale) | BSD-3 | CUDA, Python, MATLAB | line integrals; Poisson + Gaussian noise helper | per-view Euler angles ([demo 18](https://github.com/CERN/TIGRE/blob/master/Python/demos/d18_ArbitraryAxisOfRotation.py)) |
| LEAP | version/licence not verified | not verified | C++/CUDA/ROCm or CPU, PyTorch bindings ([repo](https://github.com/LLNL/LEAP)) | projectors, FBP, iterative; scatter and beam hardening with XrayPhysics | not checked |
| RTK | [itk-rtk](https://pypi.org/project/itk-rtk/) 3.0.0, 2026-11-29 | Apache-2.0 | C++/Python (GPU not checked) | cone-beam reconstruction | not checked |

- ASTRA `cone_vec` = source xyz, detector centre xyz, u vector, v vector per projection. `cyl_cone_vec` adds the curvature radius (curved third-generation detector); added in 2.4 and marked experimental. — [ASTRA 3D geometries](https://astra-toolbox.com/docs/geom3d.html)
- **How XCIST can be driven**: the loop `for viewId: for subViewId:` runs the models detector, source, gantry, ray_angles, spectrum, filters, flux, phantom through a name->callback map, then projector, scatter, detection and output callbacks. Each has a recalc flag: 0 never, 1 each view, 2 each sub-view. Only the gantry is recalculated by default. — [OneScan.py](https://github.com/xcist/main/blob/master/gecatsim/pyfiles/OneScan.py), [RunModels.py](https://github.com/xcist/main/blob/master/gecatsim/pyfiles/RunModels.py), [Physics_Default.cfg](https://github.com/xcist/main/blob/master/gecatsim/cfg/Physics_Default.cfg)
- The stock trajectory computes `beta = startAngle + 2 pi time/rotationTime` and `z = -(startZ + time x tableSpeed)`, plus tilt and an alternating in-plane focal-spot wobble. — [Gantry_Helical.py](https://github.com/xcist/main/blob/master/gecatsim/pyfiles/Gantry_Helical.py)
- The stock spectrum callback scales the flux with `protocol.mA x view time`, and rebuilds its energy bins from the spectrum file's own range. — [Spectrum.py](https://github.com/xcist/main/blob/master/gecatsim/pyfiles/Spectrum.py)
- XCIST speed: some CT simulations take a few minutes on a 12-core PC; range seconds to hours. — [PMC10151073](https://pmc.ncbi.nlm.nih.gov/articles/PMC10151073)
- CatSim validation against measurement: new focal-spot model, tuned detector temporal response, most average errors well below 5 %. [snippet; full text not reachable] — [PMC10922964](https://pmc.ncbi.nlm.nih.gov/articles/PMC10922964/)
- gVXR versus Monte Carlo on an anthropomorphic phantom: mean absolute percentage error 3.12 %, SSIM 0.99, 23 ms versus 10 days. — [gVXR-CMPB, Pointon et al. 2023](https://github.com/effepivi/gvxr-CMPB)
- MC-GPU-based CT dose tool: about 4.3e8 histories in about 23.8 s, versus 16,616 s with PENELOPE. — [Sharma et al., PMC7050822](https://pmc.ncbi.nlm.nih.gov/articles/PMC7050822). MC-GPU README states 20-40x over one CPU core. — [MCGPU](https://github.com/DIDSR/MCGPU)
- DukeSim (hybrid: ray-traced primary + MC-GPU-based scatter with grid rejection, scatter smoothed) matched real photon-counting noise within about 1-3 % mean error. It proves the architecture; an open licence was not found. — [PMC7725233](https://pmc.ncbi.nlm.nih.gov/articles/PMC7725233)

**Open data**
- Mayo/TCIA Low Dose CT Image and Projection Data: head, chest and abdomen helical scans from GE Discovery CT750i and Siemens Definition AS+/Flash; one DICOM-CT-PD file per view with rows, columns, cell spacing, detector shape, focal-centre angle, z and radius, source shifts, flying-spot mode, views per rotation and photon statistics. Data are after log and vendor corrections; raw uncorrected data are NOT available. Low-dose versions: 25 % (head, abdomen) and 10 % (chest). — [PMC7985836](https://pmc.ncbi.nlm.nih.gov/articles/PMC7985836), [Mayo library](https://ctcicblog.mayo.edu/?p=1411)

### Inferences
- **Controller-driven XCIST**: write own functions for (1) scanTrajectory using logged encoder angle and table z at view mid-time, (2) spectrumCallback using logged kV and mA, (3) outputCallback feeding a DAS model. Set recalcSpec = 1, recalcFilt = 1 and recalcFlux = 1. Set viewSampleCount >= 2 and supply angle at sub-view times.
- **Trap**: detection efficiency (Wvec) is computed only at the first view, while the stock spectrum rebuilds the energy grid from each file. When kV varies, keep one fixed energy grid (for example 5-150 keV) with zero fluence above the momentary kV. Lag uses nominal rotationTime, so a custom lag must use the true time step.
- The stock scan loop is a batch over view IDs. For live coupling either run 1-view scans (loses lag memory and reinitialises) or own the loop and call RunModels directly.
- **Recommended hybrid**: GPU line integrals per material at the true per-view geometry -> `I(E) = N0(E; kV, mAs, gamma, row) exp(-sum mu_m(E) L_m)` -> add scatter from an MC-precomputed low-resolution table over angle and z -> Poisson, lag, crosstalk, DAS. ASTRA's per-view vectors fit measured geometry most directly; check its GPL-3.0 against the product licence (TIGRE is BSD-3).
- MC throughput above is about 1.8e7 histories/s. One full view with 57,600 cells and 1e5 photons each would need 5.8e9 histories, i.e. minutes per view: noise-free scatter tables, not full MC scans.
- 23 ms per gVXR frame means about 23 s for 1000 views: near-interactive, not real time (needs 0.14-0.6 ms per view).

### Gaps
- No like-for-like benchmark across these tools on one GPU was found; no GGEMS rate in photons/s.
- LEAP, XrayPhysics and VICTRE_MCGPU licence/version could not be read (API rate limit).
- XCIST Python API may differ between PyPI 1.6.9 and the master branch read here.

## 4. Protocols, rates and data volumes in SPECT/CT and PET/CT

### Takeaway
Two reference configurations cover the range: a 16-row low-dose SPECT/CT (about 40 MB/s) and a 64-row PET/CT diagnostic scan (about 0.2-0.8 GB/s). Firmware timing only needs view triggers of 1.7-7 kHz; pixel generation can run slower than real time from a log.

### Cited Findings

| System | CT data |
|---|---|
| Symbia Pro.specta SPECT/CT | 32 or 64 slices; down to 0.33 s; 70-140 kV in 10 kV steps; up to 825 mA, 75 kW, 7.0 MHU; 70 cm bore; clinical examples 16 x 0.7 and 32 x 0.7 mm ([Siemens](https://www.siemens-healthineers.com/en-iq/molecular-imaging/spect-ct-scanner/symbia-prospecta)) |
| Symbia Intevo SPECT/CT | 80/110/130 kV, 50 kW, down to 0.5 s, 70 cm [snippet] ([Siemens](https://www.siemens-healthineers.com/en-us/molecular-imaging/spect-ct-scanners/symbia-intevo)) |
| Discovery NM/CT 670 | 80/100/120/140 kV, 10-440 mA [snippet, reseller table, garbled] ([comparison](https://www.oncologysystems.com/?p=20485)) |
| Biograph mCT PET/CT | 40/64/128 slices, 70-140 kV, 80 kW (100 kW option), 1.0-0.28 s [snippet] ([Siemens](https://www.siemens-healthineers.com/en-us/molecular-imaging/pet-ct/biograph-mct)) |
| Biograph Vision PET/CT | 80 kW (100 kW option), 0.33/0.305/0.285 s [snippet] ([Siemens](https://usa.healthcare.siemens.com/molecular-imaging/pet-ct/biograph-vision)) |

- Low-dose SPECT/CT protocol study (Intevo Bold, 177Lu): 80/110/130 kVp at 20-50 quality reference mAs, pitch 1.5; CTDIvol 0.9 mGy (80 kVp, 20 mAs), 1.5 mGy (110, 20), 3.6 mGy (130, 35); attenuation correction hardly affected. — [PMC11266317](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11266317/)
- Hybrid-imaging CTDIvol reference levels: 2.2 mGy cardiac attenuation correction only, 2.9 mGy SPECT/CT lung localisation, 6.4 mGy PET/CT brain attenuation correction only; adult protocols spanned 10-300 mAs. [snippet] — [EJNMMI Physics 2023](https://link.springer.com/article/10.1186/s40658-023-00553-8) (attribution within the result set not verified)
- Diagnostic references: head 120 kV, 300 mA, 1 s, mean CTDIvol 56.8 mGy (GE); chest 80-120 kV, 0.5 s, 6.4 mGy (GE) or 0.28-0.3 s, 6.6 mGy (Siemens); abdomen 0.5 s, 12.2 mGy (GE) and 15.6 mGy (Siemens). — [PMC7985836, Table 1](https://pmc.ncbi.nlm.nih.gov/articles/PMC7985836)

### Inferences
Own arithmetic, 2 bytes/sample, assumed channel counts:

| Case | MB/rotation | View period | MB/s | Gbit/s |
|---|---|---|---|---|
| 16 rows x 700 ch x 1000 views, 0.6 s | 22 | 600 µs | 37 | 0.30 |
| 64 x 900 x 1000, 0.5 s | 115 | 500 µs | 230 | 1.8 |
| 64 x 900 x 2320 (flying spot), 0.33 s | 267 | 142 µs | 810 | 6.5 |
| 320 x 900 x 1000, 0.275 s | 576 | 275 µs | 2095 | 16.8 |

- Table: `v = pitch x N x T / t_rot`. 16 x 0.7 mm, pitch 1.5, 0.6 s: 28 mm/s, 16.8 µm per view.
- Real-time ray load for 64 x 900 x 1000 at 0.5 s: 1.15e8 rays/s; with 2x2 source, 2x2 cell and 2 sub-view samples x32.
- Time steps: HV ripple/resonance 0.1-1 µs (only in a detailed generator model; use an averaged model in the scan loop), kV/mA control 10-50 µs, view 142-600 µs, gantry/table control about 1 ms, thermal 0.1-1 s.

### Gaps
- Channels and views per rotation of these hybrid systems, table feed accuracy and pitch ranges are not on the pages read; vendor data sheets are needed.
- Current Biograph and GE Omni/StarGuide CT options were not covered.

## 5. Calibration, corrections, dose, AEC

### Takeaway
The minimum correction chain is offset, air/reference normalisation, log, water beam hardening, HU scaling, plus geometry calibration; XCIST implements the first four. IEC 60601-2-44 has a new 2026 edition 4.0 that changes dose display and dose-check requirements.

### Cited Findings
- XCIST runs separate air, offset and phantom scans and a "prep" step with gain and offset correction, negative log and water beam-hardening correction, writing .air, .offset, .scan and .prep files. — [CatSim.py](https://github.com/xcist/main/blob/master/gecatsim/pyfiles/CatSim.py), [PMC10151073](https://pmc.ncbi.nlm.nih.gov/articles/PMC10151073)
- AEC theory: to hold detected intensity constant, mA grows exponentially with thickness relative to a reference patient; expressed with a half-value layer of 3.6 cm water. Clinical practice weakens this with strength b (b = 1 constant noise; b = 0.36 abdomen/pelvis, 0.28 thorax; effective HVL 10 cm abdomen and 13 cm thorax). — [PMC4488908](https://pmc.ncbi.nlm.nih.gov/articles/PMC4488908)
- Three AEC modes: angular, z axis, combined; reported dose saving 40-50 %. [snippet] — [PMC4488908](https://pmc.ncbi.nlm.nih.gov/articles/PMC4488908)
- IEC 60601-2-44 edition 4.0 (2026) replaces edition 3 (2009, amendments 2012 and 2016): new requirements for size-specific dose estimate (per IEC 62985), CTDIvol for scan projection radiographs, revised dose notification/alert; new CTDIvol(z) definition. [snippet] — [ANSI webstore preview](https://webstore.ansi.org/preview-pages/IEC/preview_iec60601-2-44%7Bed4.0%7Den.pdf)
- CTDI per US regulation: dose profile integral along z divided by (nominal slice thickness x number of slices); CTDI100 may substitute. [snippet] — [21 CFR 1020.33](https://www.michigan.gov/documents/lara/21cfr1020_33_Computed_tomography_525703_7.pdf), [FDA guidance](https://fda.gov/media/78382/download)
- Acceptance/constancy test standards recognised by FDA: IEC 61223-3-5 and IEC 61223-2-6. [snippet] — [FDA](https://www.fda.gov/radiation-emitting-products/medical-x-ray-imaging/information-industry-x-ray-imaging-devices)
- Water tolerance: GE ±3 HU; European guidelines ±4 HU for water and ±5 HU for other materials from baseline; measured HU depends on scanner and kVp. [snippet] — [Cropp et al., PMC5714621](https://pmc.ncbi.nlm.nih.gov/articles/PMC5714621/)

### Inferences
Standard equations (uncited):
- `p = -ln[ (S - O)/(A - O_A) x (R_A/R) ]`; O = dark offset, A = air scan at the same kV, bowtie and collimation, R = reference channel or mAs. The reference channel cancels mA error but not spectral change.
- Water beam hardening: polynomial `p_c = sum a_n p^n` per channel and kV, fitted to simulated or measured water thicknesses.
- `HU = 1000 (mu - mu_w)/(mu_w - mu_air)`.
- `CTDIw = CTDI100,c/3 + 2 CTDI100,p/3`; `CTDIvol = CTDIw/pitch`; `DLP = CTDIvol x L`. Model as a table (kV, collimation, phantom) x mAs/pitch x bowtie factor.
- AEC in firmware: `mA(theta,z) = mA_ref exp[b (A(theta,z) - A_ref)]`, A = water-equivalent attenuation from the localiser, then clamp to tube limits and filament slew rate. Noise `sigma ~ exp(A/2)/sqrt(mAs x slice)`.
- Because the simulator knows the truth, calibration should be done by simulated service scans (air, water, wire/bead phantom), never by copying truth into the correction tables. Only then do drift and miscalibration appear.

### Gaps
- IEC clause texts and tolerances for kV, mA and table movement are paywalled/not read; AAPM TG-233 was located ([PDF](https://www.aapm.org/pubs/reports/RPT_233.pdf)) but not read.
- No source quantifying geometric calibration tolerance for a third-generation clinical scanner.

## 6. How hardware faults show in the image

### Takeaway
All faults below arise naturally if injected before the log step in a per-view model. Direct evidence was found for dead channels, spit and focal-spot drift; the rest is derived from geometry.

### Cited Findings
- Gain or offset error of one detector element gives circles or partial circles (rings). [snippet] — [J Nondestruct Eval 2022](https://link.springer.com/article/10.1007/s10921-022-00914-w). A dead channel gives a full missing line in the sinogram; a near-dead one gives unstable values. [snippet] — [arXiv 2601.20995](https://arxiv.org/html/2601.20995)
- Tube spit: about 1 ms without photons, so a block of views is lost. — [US7114850B2](https://patents.google.com/patent/US7114850B2/en)
- Detector lag causes loss of resolution and ring bands. — [doi 10.1109/42.887840](https://scilit.com/publications/33cc83ffd0afa8aaa7181975d0c17770)
- Focal-spot thermal and mechanical shift moves the beam along z on the detector; closed-loop collimator tracking compensates. — [US8331529B2](https://patents.google.com/patent/US8331529B2/en), [US5949843](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/5949843) [snippet]
- Beam hardening and scatter both cause dark streaks between dense objects; ring, helical and cone-beam artefacts are separate classes. [snippet] — [Boas & Fleischmann 2012](https://scispace.com/pdf/ct-artifacts-causes-and-reduction-techniques-3km19o9ami.pdf)

### Inferences

| Injected fault | Where in model | Expected image sign (derived) |
|---|---|---|
| kV drift | spectrum at view | HU shift and wrong beam-hardening correction (cupping, bone HU error); fast ripple is mostly normalised by the reference channel |
| mA drift/ripple | flux at view | noise changes; no HU change if the reference channel works; shading if it fails |
| Spit | flux = 0 for about 2-7 views | streaks or fine view-aliasing after interpolation |
| Dead/drifting channel | gain/offset vector | ring of radius `r = SID sin(gamma_channel)`; full ring over 360°, arcs in helical |
| Row/module gain error | gain by module | band rings |
| Table speed error e | z(t) versus assumed z | length scaling by (1+e), helical windmill/step errors, PET/SPECT-CT misregistration along z |
| Table start offset | z0 | rigid z shift: attenuation map mismatch in PET/SPECT |
| Gantry angle error/jitter | theta(t) | constant: rotated image; periodic: distortion/blur growing with radius |
| Centre-of-rotation or in-plane focal shift | src x | double edges/tuning-fork shapes, blur |
| Focal-spot z drift | src z, collimator | row-dependent shading, beam clipped by blades, reference error |
| Bearing wobble | per-view gantry pose | blur and streaks at one or two cycles/rev |
| Rotor slow/anode hot | mA limit or interlock | scan abort, cooling delay |

- Size check: at 0.5 s/rotation (720°/s) a 10 µs view-trigger timestamp error is 0.0072°, i.e. 25 µm at 200 mm radius: harmless. A one-view slip (0.36° at 1000 views) is 1.26 mm at 200 mm: visible. So the encoder-to-view trigger link is the critical firmware interface.
- Images show faults only if reconstruction uses the nominal or encoder-reported geometry while projection uses the true mechanical state. Keep these two state vectors separate.

### Gaps
- No single paper with calibrated fault-magnitude to HU-error curves was found; run a parameter sweep in the simulator instead.
- No verified numeric kV, mA, table or focal-spot tolerances.
