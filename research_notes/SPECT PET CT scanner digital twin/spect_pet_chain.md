# SPECT and PET chain of a 3-modality SPECT/PET/CT scanner: from tracer to list mode

Conventions. "Cited Findings" were read in the named source unless marked [search summary], which means only a search engine's summary was seen, not the page itself. "Inferences" are calculations or engineering judgement made for these notes. Research date: 31 December 2026. GitHub release pages show day and month only; years marked (inferred) come from release order.

## 1. Sources and physics of emission

### Takeaway
Evaluated decay data (LNHB/DDEP) give everything needed for the source term. The physics that sets the images is: attenuation, scatter, collimator (SPECT), and for PET positron range, acollinearity, scatter, randoms, dead time and Lu-176 background.

### Cited Findings

Decay data, photons per 100 decays, LNHB/DDEP evaluations (read from the table PDFs):

| Nuclide | Half-life | Main photon lines, keV (per 100 decays) | Source |
|---|---|---|---|
| Tc-99m | 6.0067(10) h | 140.511 (88.5); Tc K x-rays 18-21 | [LNHB Tc-99m](http://www.lnhb.fr/nuclides/Tc-99m_tables.pdf) |
| Lu-177 | 6.6443(9) d | 208.366 (10.425); 112.950 (6.223); 321.3 (0.21); 249.7 (0.20); 136.7 (0.047); Hf K x-rays 54.6-65.3. Possible impurity Lu-177m, 160.4 d | [LNHB Lu-177](http://www.lnhb.fr/nuclides/Lu-177_tables.pdf) |
| I-131 | 8.0233(19) d | 364.489 (81.2); 636.989 (7.12); 284.305 (6.14); 80.185 (2.607); 722.911 (1.786); 503.0 (0.354) | [LNHB I-131](http://www.lnhb.fr/nuclides/I-131_tables.pdf) |
| I-123 | 13.2234(37) h | 158.97 (83.25); 528.96 (transition 1.28); 440.0 (0.43); 538.5 (0.39); 505.3 (0.27); Te K x-rays 27-32 (strong) | [LNHB I-123](http://www.lnhb.fr/nuclides/I-123_tables.pdf) |
| F-18 | 1.8289 h (109.7 min) | 511 (193.72, i.e. about 96.9 % positron branch) | [LNHB F-18](http://www.lnhb.fr/nuclides/F-18_tables.pdf) |
| Ga-68 | 67.83(20) min | 511 (177.8, i.e. about 88.9 % positron branch); 1077.34 (3.235) prompt gamma | [LNHB Ga-68](http://www.lnhb.fr/nuclides/Ga-68_tables.pdf) |

PET resolution physics:
- Positron range blur: 0.54 mm FWHM for F-18 (endpoint 0.64 MeV), 0.92 mm for C-11, up to 6.14 mm for Rb-82. The shape is not Gaussian: sharp cusp with broad tails — [Moses 2011](https://psec.uchicago.edu/library/applications/PET/Bill_moses_fundamental_limits.pdf). Ga-68: 2.83 mm FWHM [search summary of the same table].
- Acollinearity blur is Gaussian, 0.0044 R (mm FWHM, R = detector ring radius in mm) — [Moses 2011](https://psec.uchicago.edu/library/applications/PET/Bill_moses_fundamental_limits.pdf)
- Reconstructed resolution (mm FWHM): `G = 1.25 * sqrt((d/2)^2 + s^2 + (0.0044 R)^2 + b^2 + (12.5 r)^2/(r^2 + R^2))`, with d crystal width, s positron range, b block decoding error (d/3 with optical decoding, 0 for one-to-one coupling), r the radial position. The factor 1.25 is from sampling/reconstruction — [Moses 2011](https://psec.uchicago.edu/library/applications/PET/Bill_moses_fundamental_limits.pdf)
- Fundamental limit (range + acollinearity only): 1.83 mm clinical, 0.67 mm preclinical — [Moses 2011](https://psec.uchicago.edu/library/applications/PET/Bill_moses_fundamental_limits.pdf)

Activities and protocol numbers:
- Bone SPECT, Tc-99m: average 500 MBq (300-740), 8-10 MBq/kg in adults [search summary, thesis quoting EANM] — [van den Bruggen thesis](https://books.ipskampprinting.nl/thesis/606810-vdBruggen/43)
- Lu-177-PSMA-617 therapy: 6.0 or 7.4 GBq per cycle, quantitative SPECT/CT at 24 h (RESIST-PC) [search summary] — [JNM 65:1272](https://jnm.snmjournals.org/content/65/8/1272)
- Post-therapy Lu-177 camera rates are of order 70-100 kcps [search summary] — [EJNMMI Physics 2017, PMC5762619](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC5762619/)
- F-18 image-quality QC in Switzerland uses 3.5 MBq/kg at imaging time, 4:1 spheres — [Swiss FOPH guideline V2.1](https://www.bag.admin.ch/dam/de/sd-web/xqx59QBsgo0N/Guideline_QA-of-cameras-in-nuclear-medicine.pdf)
- FDG static images are usually taken about 60 min after injection [search summary] — [EANM 2009 guideline](https://link.springer.com/article/10.1007/s00259-009-1297-4)
- Quantitative SPECT: 120-128 projections for a 128 x 128 matrix; pixel smaller than half the system FWHM. Dual-energy-window scatter correction is allowed only when there is no emission above the photopeak; otherwise triple energy window. Dead-time correction best applied per projection, needed early after I-131 mIBG or Lu-177 peptide therapy — [EANM quantitative SPECT-CT guideline](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC9931838/fullTextXML)

Lu-176 background in LSO/LYSO:
- Natural Lu holds 2.6 % Lu-176, half-life 3.76e10 y; beta mean 182 keV, maximum 593 keV, followed by 307 keV (probability 1), 202 keV (0.833), 88 keV (0.155), the rest as conversion electrons. Peaks in deposited energy near 88, 290, 395 and 597 keV. Measured 267-289 cps per cm3 of crystal — [PMC6251911](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC6251911/fullTextXML)
- uEXPLORER background: 7.5 Mcps singles, 93-94 kcps coincidences [search summary] — [EXPLORER characterisation](https://explorer.ucdavis.edu/sites/g/files/dgvnsk6796/files/inline-files/EXPLORER_Characterization_MIC2019_Final_wm.pdf)

### Inferences
- Source term for the simulator, per voxel: `A(t) = A0 * TAC(t) * 2^(-(t-t0)/T)`; photon rate = A * yield. A time-activity curve can be a gamma-variate (bolus) plus exponentials; no kinetic library was researched.
- Attenuation: mu of water is about 0.154 /cm at 140 keV and 0.096 /cm at 511 keV (textbook values, not looked up here). 10 cm of water passes about 21 % at 140 keV; a 20 cm LOR passes about 15 % at 511 keV.
- PET attenuation depends only on the whole LOR, SPECT attenuation depends on depth. A SPECT projector therefore needs the mu-map in the rotated frame at each angle.
- Standard relations to code (textbook, not fetched): randoms `R_ij = 2 tau S_i S_j`; NECR `= T^2/(T + S + R)`; paralyzable dead time `m = n exp(-n tau)`; non-paralyzable `m = n/(1 + n tau)`; TEW scatter `S = (C_low/W_low + C_up/W_up) * W_peak/2`.
- Ga-68 needs both the larger positron range and a 3.2 % prompt 1077 keV gamma that adds spurious coincidences. I-123 and I-131 need the high-energy lines (529, 637, 723 keV) because septal penetration and down-scatter come from them; leaving them out gives images that are too clean.
- Moses formula check: Biograph Vision (d = 3.2, D = 820 mm assumed, F-18) gives 3.1 mm without decoding error and 3.4 mm with d/3. Published NEMA values are 3.3-3.6 mm. Mediso AnyScan (d = 3.9, D = 848) gives 3.8 mm against a specification of <= 4.8 mm and < 5.2 mm, so real block decoding and electronics add blur. AnyScan needs a decoding error of roughly 2.5-3 mm to match.

### Gaps
- IAEA nuclear data service and the IAEA QC publication returned HTTP 402 (automated access refused); LNHB was used instead.
- The exact EANM MBq/kg figure for FDG and organ time-activity curves were not found.

## 2. SPECT detector chain

### Takeaway
Two or three NaI(Tl) heads with 60-123 PMTs, Anger logic, and exchangeable lead collimators; full numeric specifications exist for the Mediso and Siemens families. The parallel-hole equations below reproduce the published geometric sensitivity to within a few percent, so an analytic collimator model is good enough for low energies.

### Cited Findings

Collimator equations — [Van Audenhaege et al., Med Phys 42 (2015) 4796](https://indico.global/event/11694/contributions/105511/attachments/48563/92354/colimadores.pdf):
- Effective hole length `a_eff = a - 2/mu`; 1/mu = 0.37 mm for lead at 140 keV.
- Parallel-hole resolution `R_col = d (a_eff + h)/a_eff` (h = source to collimator distance). System `R_sys = sqrt(R_i^2 + R_col^2)`. The printed forms leave out the interaction depth in the crystal.
- Hexagonal-hole sensitivity depends on `d^4 / (a_eff^2 (d + t)^2)` and is independent of distance (prefactor given under Inferences).
- Knife-edge pinhole: `Sens = d_Seff^2 sin^3(theta) / (16 h^2)`; `d_Seff = sqrt(d (d + (2/mu) tan(alpha/2)) + (2/mu^2) tan^2(alpha/2))`; magnification `m = f/h`; `R = sqrt(R_i^2/m^2 + d_Reff^2 (1 + 1/m)^2)`. Tungsten mu = 3.6 /mm at 140.5 keV.
- 5 % single-septal penetration is a usual design limit.

Mediso AnyScan collimators (brochure in a public tender; geometry in mm, resolution at 10 cm, sensitivity in cpm/uCi) — [Mediso AnyScan brochure](https://storage.mtender.gov.md/get/f90f3bce-b59c-496c-80a8-af8bea87650d-1648789318922):

| Name | Hole length | Hole size | Septum | Nominal keV | Penetration | R geometric / system | Sens geometric / system |
|---|---|---|---|---|---|---|---|
| LEHS | 26 | 2.5 | 0.30 | 160 | 2.1 % | 13.7 / 14.1 | 1000 / 840 |
| LEHR | 35 | 1.5 | 0.20 | 150 | 1.0 % | 6.5 / 7.4 | 210 / 170 |
| LEUHR | 34 | 1.2 | 0.20 | 150 | 0.4 % | 5.4 / 6.5 | 140 / 110 |
| LEHRHS | 23.8 | 1.2 | 0.20 | 150 | 0.9 % | 7.0 / 7.6 | 272 / 226 |
| LEGP | 35 | 1.9 | 0.20 | 150 | 1.1 % | 8.2 / 8.9 | 340 / 290 |
| MLEGP | 28 | 1.9 | 0.50 | 200 | 1.2 % | 9.9 / 10.3 | 417 / 303 (I-123) |
| MEGP | 35 | 2.5 | 1.2 | 300 | 1.9 % | 11.1 / 11.6 | 330 / 220 (Ga-67) |
| HEGP / MHEGP | 55 | 3.4 | 1.6 | 364 | 5.9 % | 11.6 / 12.2 | 340 / 90 (I-131) |
| Pinhole | about 200 | 4, 6 or 8 | - | 364 | - | 7.2, 10.2, 13.2 | 70, 140, 230 |

Siemens Symbia collimators (hole diameter / length, mm): LEHR 1.11 / 24.05; ME 2.94 / 40.64; HE 5.06 / 59.70, hexagonal — [PMC6958958](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC6958958/fullTextXML). Septa 0.16 mm (LEHR) and 1.14 mm (ME) [search summary] — [Symbia Evo sheet](https://eclass.uth.gr/modules/document/file.php/DIB_P_132/%CE%95%CF%81%CE%B3%CE%B1%CF%83%CE%AF%CE%B5%CF%82/ergasia-specifications%202024/symbia_evo_excel_spec.sheet_updated_9_2_16pdf-03487895.pdf)

NaI(Tl) heads:
- AnyScan: crystal 593 x 470 mm, 9.5 or 15.9 mm thick, 60 or 94 PMTs, one ADC per PMT, ASIC/FPGA electronics, lead shield 12-32 mm, 40-960 keV, FOV at least 545 x 409 mm, 16 energy channels, 1024-channel analyser, on-the-fly uniformity and centre-of-rotation correction, computer-controlled PMT gain tuning — [Mediso brochure](https://storage.mtender.gov.md/get/f90f3bce-b59c-496c-80a8-af8bea87650d-1648789318922)
- Symbia Intevo: 591 x 445 mm, 9.5 mm, 59 hexagonally arranged PMTs, FOV 533 x 387 mm, 9.9 % at 140 keV, 91 cps/MBq LEHR at 10 cm — [PMC10082889](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC10082889/fullTextXML)
- Energy windows in that work: Tc-99m one 20 % window at 140.5 keV; Lu-177 two 15 % windows at 113 and 208 keV — [PMC10082889](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC10082889/fullTextXML)
- Dead time: Symbia T6 with Lu-177, paralyzable tau = 0.78 +/- 0.03 us; cameras behave as paralyzable below about 375 kcps [search summary] — [PMC5762619](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC5762619/), [PMC7214567](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7214567/)
- I-131 therapy: dead-time losses of 50-90 % over the abdomen reported [search summary, same search]; exact source paper not opened.

Positioning and list mode:
- Anger logic: energy = sum of PMT signals, position = centroid; the centroid is nonlinear, so thresholds and calibration look-up tables are used. Research cameras send the raw PMT values and a timestamp per event from one FPGA (list mode with nine PMT values per event in FastSPECT II) [search summary] — [PMC4824558](https://pmc.ncbi.nlm.nih.gov/articles/PMC4824558), [PMC2945369](https://pmc.ncbi.nlm.nih.gov/articles/PMC2945369)

CZT (GE StarGuide, NEMA NU 1-2018):
- 12 columns in a ring, 80 cm bore, 7 modules per column, 16 x 16 pixels of 2.46 mm, 7.25 mm thick, 27.5 cm axial, 40-279 keV, tungsten parallel holes registered to pixels, effective septal length 17.72 mm at 140 keV. Results: energy resolution 5-6 %, maximum rate 760 kcps, 7.2 mm at 10 cm, SPECT with scatter 4.2 / 3.7 / 3.6 mm (centre/radial/tangential), 97 cps/MBq per head, 520 kcps/(MBq/cc) volume sensitivity — [PMC11272762](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC11272762/fullTextXML)
- CZT spectra have a low-energy tail even without scatter (charge sharing, incomplete collection); standard TEW therefore overestimates scatter [search summary] — [PMC11090119](https://pmc.ncbi.nlm.nih.gov/articles/PMC11090119), [OSTI 22482424](https://www.osti.gov/biblio/22482424)

Gantry motions that firmware must drive:
- Heads at 90, 102 (brochure) or 120 (web page) and 180 degrees, 540 degree gantry rotation, infrared body contouring in the detector or on collimator touch plates, robotic pre-programmed motions, CAN-connected automation computer, 70 cm aperture — [Mediso brochure](https://storage.mtender.gov.md/get/f90f3bce-b59c-496c-80a8-af8bea87650d-1648789318922), [Mediso product page](https://mediso.com/product/integrated-spectctpet-systems/anyscan-trio-spectctpet)

### Inferences
- Hexagonal prefactor: `g = (sqrt(3)/(8 pi)) * (d/a_eff)^2 * (d/(d+t))^2` (0.0689, i.e. K = 0.26). Calculated geometric sensitivity for Tc-99m (0.89 photons/decay) against the Mediso table: LEHR 203 vs 210, LEUHR 130 vs 140, LEHRHS 271 vs 272, LEGP 343 vs 340, LEHS 1063 vs 1000 cpm/uCi. Agreement is 7 % or better.
- The simple resolution formula gives 5.9 mm for LEHR at 10 cm against 6.5 mm published; the difference (about 10 %) is mostly the missing gap and interaction depth. Use `h + B` with B of 10 mm or so, or fit B.
- LEHR geometric efficiency is about 1e-4: only 1 photon in 10,000 passes. This is why plain Monte Carlo is slow for SPECT and why ARF, forced detection or analytic collimators are used.
- Expected image rate: LEHR system 170 cpm/uCi = 77 cps/MBq per head. 500 MBq in a patient, with attenuation and decay, gives of order 5-15 kcps per head, or 100-300 k counts in a 20 s view. A firmware model at 1-20 kcps is cheap; stress tests go to 600 kcps.
- Minimum event model for firmware: for each photon draw (x, y, z, E); share light over 60 PMTs with a light-response function; Poisson photoelectrons; exponential pulse (NaI decay about 230 ns, textbook) through shaper and ADC; the firmware does baseline, trigger, integrate, pile-up reject, centroid, energy correction (Z map), linearity displacement map, uniformity map, energy window, then list mode or histogram. Calibration faults (PMT gain drift, wrong COR, bad map) then give the real artefacts: hot or cold tube spots and rings.
- Step-and-shoot: angle fixed, dead time between views while the gantry moves. Continuous: every event needs the current angle, so list mode must carry encoder time tags. The same time-tag path serves gating and bed motion.

### Gaps
- No open description of a commercial gamma camera's correction-table formats or service protocols was found.
- PMT light-response parameters for a 60-tube head were not found; they must be simulated or fitted to 3.4-3.6 mm intrinsic FWHM and about 9.5 % energy resolution.

## 3. PET detector chain

### Takeaway
A PET ring for the 3-modality machine can be modelled on the AnyScan (24 LYSO/PMT detectors, 15.2 cm axial). Modern SiPM scanners with 3.2 mm crystals and 210-230 ps timing are the performance target. The coincidence processor, dead time and randoms are the parts where firmware behaviour changes the data most.

### Cited Findings

| Parameter | Mediso AnyScan PET | Biograph Vision 600 | Biograph Vision Quadra |
|---|---|---|---|
| Crystal | LYSO 3.9 x 3.9 x 20 mm, 24,624 pixels | LSO 3.2 x 3.2 x 20 mm, 5 x 5 mini blocks, 4 x 2 mini blocks per block | same crystal, 320 crystals axially |
| Sensor | 288 TOF PMTs, 24 detectors | SiPM 16 x 16 mm, 16 outputs, 38 blocks x 8 rings | SiPM, 32 block rings |
| Axial FOV / bore | 15.2 cm / 70 cm, ring 84.8 cm | 26.1 cm / 78 cm | 106 cm |
| Coincidence window | 5 ns (scalable) | not stated in paper | not stated in paper |
| Sensitivity | >= 4.2 (brochure), 5.0 cps/kBq (510(k), 435 keV LLD) | not captured | 83.4 (MRD 85), 176.0 cps/kBq (MRD 322) |
| Resolution near centre | <= 4.8 mm (brochure), < 5.2 mm (510(k)) | 3.6 transverse, 3.5 axial | 3.3 / 3.4 / 3.8 mm |
| TOF | TOF PMTs, value not published | about 210 ps | 225-230 ps |
| Peak NECR | not published | not captured | 1,613 / 2,956 kcps at 27.49 kBq/mL |
| Scatter fraction | <= 44 % | not captured | 36-37 % |
| Sources | [brochure](https://storage.mtender.gov.md/get/f90f3bce-b59c-496c-80a8-af8bea87650d-1648789318922), [510(k) K253844](https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253844.pdf) | [van Sluis 2019](https://jnm.snmjournals.org/content/60/7/1031) | [Prenosil 2022](https://jnm.snmjournals.org/content/63/3/476) |

- uEXPLORER: 194 cm axial, 174 kcps/MBq, peak NECR about 2 Mcps [search summary] — [JNM 62:861](https://jnm.snmjournals.org/content/62/6/861.abstract)
- PennPET Explorer: 3.86 x 3.86 x 19 mm crystals coupled 1:1 to digital SiPMs; energy window 440-660 keV; coincidence window 4 ns; the data format supports up to 5 ns with 8 bits of 19.5 ps. Singles are recorded at 8 bytes per event, up to 100 Mcps per ring segment to SSD; a 16-core Xeon sorts 300 million events/s into prompt and delayed lists; 150 Mcps total in a bolus study; coincidence file is 10-20 times smaller than the singles file — [Karp 2020](https://psec.uchicago.edu/library/applications/PET/Karp_PennPET_Explorer_2020_136.full.pdf)
- Normalisation there: a line source in a thin tube rotates at 2 rpm; ratio of measured to analytic data gives the factors — [Karp 2020](https://psec.uchicago.edu/library/applications/PET/Karp_PennPET_Explorer_2020_136.full.pdf)
- PETsys: readout "typically has several 10,000 channels" at the order of 100 kcps per channel; total-body PET about 60 M single interactions/s and 4 M coincidences/s — [PETsys at AMICSA 2025](https://indico.esa.int/event/480/contributions/11168/attachments/6800/12336/6_Petsys_AMICSA2025_MSilveira.pdf)

### Inferences
- AnyScan geometry solved from the numbers: 24,624 / 24 = 1,026 crystals per detector = 27 x 38; 288 / 24 = 12 PMTs per detector; 38 x 4.0 mm = 15.2 cm axial; 648 crystals per ring gives 4.11 mm pitch at 84.8 cm. All consistent, but the 27 x 38 split is a deduction.
- Lu-176 background of that ring: 24,624 crystals x 0.304 cm3 = 7,490 cm3, times about 280 cps/cm3 = about 2 Mcps singles before the energy window. This is free test data: it exercises firmware with no source, and it is what real machines use for daily checks.
- TOF position blur = c * CTR / 2: 214 ps gives 32 mm, 300 ps gives 45 mm, 500 ps gives 75 mm.
- Block decoding model: PMT or SiPM corner signals A, B, C, D give x = (A+B-C-D)/sum; a flood map with look-up table assigns the crystal. Firmware needs per-block crystal map, per-crystal energy peak and per-crystal time offset tables.
- Coincidence processor to implement: time-sorted singles, window tau, minimum sector difference (FOV gate), prompt queue plus delayed queue for randoms, and a stated policy for multiples.

### Gaps
- Vision 600 sensitivity, NECR and window values (often quoted as 16.4 cps/kBq, 306 kcps, 4.7 ns, 435-585 keV) were not confirmed from the source.
- DOI: only confirmed that multi-layer DOI designs are simulated by gPET (section 5); no clinical scanner DOI specification was collected.

## 4. Real triple-modality systems

### Takeaway
Yes, clinical SPECT/CT/PET exists: Mediso AnyScan puts SPECT, CT and PET gantries in line on one shared table and calls itself the first of its kind. It received FDA clearance (510(k) K253844) dated 30 December 2025. It is by far the best reference machine for this digital twin because its numbers are public. It scans the modalities one after another, not simultaneously.

### Cited Findings

Clinical:
- Family members with all three: AnyScan DUO, TRIO, TRIO-IQMAX and TRIO-TheraMAX SPECT/CT/PET. DUO/TRIO = 2 or 3 SPECT heads; IQMAX = 123 PMTs with 9.5 mm crystal; TheraMAX = 123 PMTs with 15.9 mm crystal. "Maintains independent functionality of the SPECT, CT and PET components". SPECT cleared up to 588 keV. Predicates: Symbia 6.7 and Biograph Horizon — [FDA K253844](https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253844.pdf)
- Brochure: "The first triple modality human NM imaging system of the world"; order on the rail is table, SPECT, CT, PET; the PET has its own gantry under a common PET/CT cover; field-upgradable from SPECT only to all three, and can be split later — [Mediso brochure](https://storage.mtender.gov.md/get/f90f3bce-b59c-496c-80a8-af8bea87650d-1648789318922)
- Table: carbon fibre, two sections, attenuation below 9 %; horizontal travel 388.5 cm; SPECT/whole-body scan length 212 cm (245 with extension); SPECT/CT or CT 205 cm; height 46-83 cm (option 95); patient 229 kg; "Intelligent CAN connected industry standard interface to gantry" — [Mediso brochure](https://storage.mtender.gov.md/get/f90f3bce-b59c-496c-80a8-af8bea87650d-1648789318922)
- CT part: 16 slices (24 x 896 elements), 70 cm bore, 0.5-2 s rotation, 80/100/120/140 kV, 10-440 mA, 60 kW, 7.5 MHU, 20 mm coverage, helical scan length 1,920 mm — [FDA K253844](https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253844.pdf)
- Current web page: three NaI heads, up to 600 kcps, whole-body SPECT 230 cm in 10-20 min, PET 24 detectors, 67 cm transaxial FOV (the older brochure says 50 cm) — [Mediso product page](https://mediso.com/product/integrated-spectctpet-systems/anyscan-trio-spectctpet)
- Earlier hybrids: the GE/Elgems Millennium "Hawkeye" (1999) combined SPECT, low-resolution CT and coincidence detection of 511 keV photon pairs with the same two NaI heads; one unit at UCSF had a thick crystal and coincidence circuits [search summary] — [UCSF](https://radiology.ucsf.edu/research/labs/ucsf-physics-research-laboratory/dual-modality-spect)
- No clinical simultaneous PET+SPECT scanner was found. Nearest: a Compton camera imaged F-18-FDG and Tc-99m-DMSA together in a volunteer in 2019, resolution not clinical — [Physics World](https://physicsworld.com/a/compton-camera-simultaneously-images-pet-and-spect-tracers-in-human-body/); a 2026 small-phantom prototype with three stacked crystal layers does PET, SPECT and both at once — [JNM 67 suppl. 261419](https://jnm.snmjournals.org/content/67/supplement_1/261419) [both search summaries]

Preclinical:

| System | PET | SPECT | Source |
|---|---|---|---|
| Mediso nanoScan SPECT/CT/PET | LSO 1.12 x 1.12 x 13 mm; 0.7 mm (iterative), 1.25 mm FBP; 10.5 % sensitivity at 250-750 keV; NECR 1,100 kcps mouse at 80 MBq | NaI 9.5 mm, multi-pinhole, 0.3 mm, 13,000 cps/MBq, bore 27 cm | [Mediso](https://mediso.com/product/pre-clinical-products/nanoscanr-spectctpet) |
| Siemens Inveon (docked or integrated) | 1.63 mm FWHM at centre | 0.84 mm, 0.5 mm pinhole at 25 mm radius | [EJNMMI 38:742](https://eprints.lib.hokudai.ac.jp/repo/huscap/all/48719/EJNMMI38-4_742-752.pdf) [search summary] |
| TriFoil Triumph II | about 1 mm, 7.5 cm axial | CZT, 0.5 mm, up to 6,500 cps/MBq | [TriFoil brochure](https://tiful.biu.ac.il/files/logistics/trifoil_brochure-triumph_ii.pdf) [search summary] |
| MILabs VECTor/CT (simultaneous) | below 0.8 mm, through 48 clusters of 4 pinholes | 0.5 mm at the same time | [JNM 54:306](https://jnm.snmjournals.org/content/54/2/306.full.pdf) [search summary] |
| Albira | trimodal, monolithic crystals with multi-anode PMTs | better than 0.8 mm | [UPV author version](https://riunet.upv.es/bitstream/10251/46182/2/Version_Autor.pdf) [search summary] |

### Inferences
- Philips Gemini and Siemens Biograph are PET/CT, and Symbia is SPECT/CT; none of the sources found shows either as a clinical triple system. In the 510(k), Mediso needed two separate Siemens predicates, which supports this.
- Because the three gantries are sequential along one rail, the twin's most important shared mechanical errors are table deflection between the three planes, table position accuracy, and gantry-to-gantry alignment. The acceptance figure is co-registration error <= 4 mm (AnyScan), 1.38 mm maximum measured (Quadra).

### Gaps
- Mediso does not publish table speeds, motor data, gantry rotation speed for SPECT, or internal CAN protocol; none was found.
- AnyScan TOF resolution and NECR are not in the 510(k) summary or the brochure.

## 5. Simulators and projectors

### Takeaway
Use two levels. (1) Fast analytic projection (PyTomography or parallelproj/STIR) plus Poisson noise, turned into time-ordered events, for the live twin. (2) GATE 10 as the slow reference to make scatter, collimator and detector response tables and to validate. MCGPU-PET is the simplest free GPU Monte Carlo for PET. No open GPU Monte Carlo for SPECT with a clear licence and ready collimator was confirmed.

### Cited Findings

| Tool | Licence | Language / GPU | Version, date | Fit for this job |
|---|---|---|---|---|
| GATE 10 (opengate) | LGPL-3.0 | Python on Geant4 11.4.x; Python 3.10-3.14; CPU threads; no GPU transport found | 10.0.0 Nov 2024; 10.1.0 30 Mar, 10.1.1 21 Jul, 10.1.2 10 Nov (2026, inferred) | Full SPECT + PET + CT physics, moving volumes from Python |
| Geant4 | Geant4 Software License | C++ | 11.4 on 5 Dec 2025; 11.4.2 June 2026; 11.5.0 shown as latest | Base of GATE |
| SIMIND | No named licence; "exclusively for research, educational, and training purposes"; binaries only | Fortran, CPU, MPI | 9.0, dated 08/10/2026 (day/month order unclear) | SPECT; fast and well validated |
| SimSET | Licence not found | C | 2.9.1 newest found; 2.9 was 22 Apr 2009 | Old; not recommended |
| MCGPU-PET | CC0 / public domain (FDA) | CUDA C | no tagged release; data set version 2, 11 Jan 2024 | PET trues and scatter fast; no detector physics |
| gPET | code promised on GitHub; licence not checked | CUDA | multi-layer extension, arXiv March 2026 | PET with detector and DOI layers |
| UMC-PET | availability not confirmed | GPU | paper 2024 | PET, voxelised scanner |
| GGEMS | GPL-3.0-or-later | C++17 / OpenCL + Python; NVIDIA and AMD | 1.3.1 development | CT/CBCT, dosimetry; SPECT possible with own collimator; no digitizer |
| PyTomography | MIT | Python/PyTorch, GPU | documentation 4.0 | SPECT, PET and CT system matrices; SIMIND, GATE, PETSIRD readers |
| STIR | not read (Apache-2.0 from memory) | C++/Python; CUDA through parallelproj | 6.5.0, 9-10 Nov 2026 | Reference PET/SPECT projector and reconstruction |
| SIRF | not read | Python over STIR/Gadgetron | 3.10.1, 18 June (year not shown) | Higher-level Python |
| parallelproj | Apache-2.0 | Python array API; CPU/CUDA | libparallelproj 2.0 exists | TOF sinogram and list-mode ray projection |
| CASToR | GPL v3 | C++ | 3.2.1 seen in a third-party bundle | Reconstruction of PET/SPECT/CT |

Sources: [opengate repo](https://github.com/OpenGATE/opengate), [opengate releases](https://github.com/OpenGATE/opengate/releases), [Geant4 11.4](https://geant4.org/news/2025-12-05-release11-4) [search summary], [SIMIND downloads](https://www.msf.lu.se/en/research/simind-monte-carlo-program/downloads), [SimSET news](https://depts.washington.edu/simset/old_websites/html.2.9.1/news/news_home.html) [search summary], [MCGPU-PET](https://github.com/DIDSR/MCGPU-PET), [MCGPU-PET data set](https://data.mendeley.com/datasets/k5x2bsf27m), [gPET multi-layer](https://arxiv.org/pdf/2603.07327), [GGEMS](https://github.com/GGEMS/ggems), [PyTomography repo](https://github.com/PyTomography/PyTomography), [PyTomography docs](https://pytomography.readthedocs.io/en/latest/), [STIR releases](https://github.com/UCL/STIR/releases), [SIRF releases](https://github.com/SyneRBI/SIRF/releases), [parallelproj](https://github.com/KUL-recon-lab/parallelproj), [CASToR licence/version](https://idoimaging.com/programs/360) [search summary]

GATE 10 details:
- About ten digitizer actors that chain (energy, position, time blurring, efficiency, readout), ROOT output at each step; coincidence sorter with six policies for multiples; back-to-back, ion and positron sources; acollinearity modelled; dynamic parametrisation lets volumes, CT images or sources change per run interval — [GATE 10 part I](https://arxiv.org/html/2507.09842v2)
- Pile-up actor added in 10.1.0, dead-time actor in 10.1.1, multi-threaded coincidence sorting in 10.1.1. The paper (written earlier) still lists dead time and pile-up as in development — [opengate releases](https://github.com/OpenGATE/opengate/releases)
- SPECT free-flight variance reduction is about 50 times faster than analog; ARF with GAN sources more than 100 times — [GATE 10 part I](https://arxiv.org/html/2507.09842v2)

Speed (events or histories per second):
- GATE, full Vereos PET model: about 3,000 primary positrons/s; one scatter-phantom point took about 80 h (slow physics list, not optimised) — [Salvadori 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7183520)
- GATE single core, small PET: 1e8 histories in 102,044-141,874 s (28-39 h). gPET on an L40S was 772-1,047 times faster at 1e8 histories, but only 80-90 times at 1e6 — [gPET multi-layer](https://arxiv.org/pdf/2603.07327)
- MCGPU-PET, conflicting claims: the repository README says up to 1 million coincidences/s and 10 million scatter coincidences in 13 s — [README](https://github.com/DIDSR/MCGPU-PET); the data-set page says more than 100 million coincidences/s — [Mendeley](https://data.mendeley.com/datasets/k5x2bsf27m); independent use on A6000 GPUs: 6e10 scatter coincidences in about 36 h, 2.5e7 in about 40 s — [arXiv 2509.05047](https://arxiv.org/html/2509.05047v2)
- UMC-PET: 1,500-2,000 times PeneloPET on one Xeon core, on an 11 GB RTX 2080 Ti [search summary] — [ADS](https://ui.adsabs.harvard.edu/abs/2024PMB....69c5018G/abstract)
- SARec (SPECT, CUDA, ARF collimator tables, not confirmed as public): 3,200 million photons/s on four GTX Titan X; Lu-177 reconstruction about 20 s per iteration at 128^3; ARF table made in about 8 min; line profiles within 3 % of measurement — [PMC5754277](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC5754277/fullTextXML)
- GGEMS-type GPU SPECT code: 18-27 times faster than GATE (2016) [search summary] — [PubMed 27163656](https://pubmed.ncbi.nlm.nih.gov/27163656/)

Fidelity:
- GATE Vereos vs experiment: singles within 1 %, prompts and randoms within 3 %, trues within 5 %, scatter up to 18 %, sensitivity 7.9 % high, peak NECR 175.6 vs 159.4 kcps. Digitizer used: 461 kHz background, 11.2 % energy resolution, 86.5 % efficiency, 220 ps per single, 449.68-613.20 keV, 2.0115 ns window, paralyzable dead time and pile-up of 5.9 ns — [Salvadori 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7183520)
- SIMIND vs Symbia Intevo: Tc-99m 107.3 vs 110.1 cps/MBq, Lu-177 20.4 vs 18.3 cps/MBq; resolution 7.8 vs 8.3 mm and 12.4 vs 11.8 mm — [PMC10082889](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC10082889/fullTextXML)
- A GATE model of a Mediso AnyScan SCP with LEHR and MLEGP collimators was validated with Tc-99m and Lu-177 [search summary; probably the paper linked here, which could not be opened] — [EJNMMI Physics 2023](https://link.springer.com/10.1186/s40658-023-00581-4)
- MCGPU-PET does not track electrons or positrons, has a simple cylindrical scanner without detector interactions, and its phase-space output is not in time order — [README](https://github.com/DIDSR/MCGPU-PET), [arXiv 2509.05047](https://arxiv.org/html/2509.05047v2)

### Inferences
- When analytic is enough: tests of firmware timing, histogramming, motion, gating, COR, uniformity correction, bed stitching, reconstruction chain, and Tc-99m or F-18 images that look right. Add scatter as a smooth kernel or tabulated fraction (36-44 % for PET).
- When Monte Carlo is needed: I-131, I-123 and Lu-177 septal penetration and down-scatter; dual isotope; scatter-correction validation; detector changes; anything claimed as quantitative.
- Event synthesis from analytic data: compute expected counts per LOR or pixel for the current pose, draw Poisson counts for a short slice (for example 1-10 ms), give each event a uniform time in the slice, then an energy, TOF and depth from distributions. This gives time-ordered list mode, which MCGPU-PET does not.
- Moving geometry driven by the controller: recompute the expectation when the simulated gantry or table encoder moves. Only the analytic projector can do this live. GATE needs a list of poses fixed before the run, so run it on recorded trajectories.
- Real-time budget: SPECT 10-100 k events/s is easy on CPU. PET at 5-10 M singles/s is a GPU or C++ job. GATE at 3,000 decays/s is about 1e5 times slower than a 370 MBq patient, so never live.
- Licence note: LGPL and GPL tools are best called as separate programs or Python packages; MIT, Apache-2.0 and CC0 parts (PyTomography, parallelproj, MCGPU-PET) can be built in. SIMIND may not be redistributed without asking, since no licence is stated.

### Gaps
- GATE 9.x last release date, exact STIR and SIRF licence text, and gPET / UMC-PET repository licences were not verified.
- No published benchmark of SIMIND against GATE 10 for the same Lu-177 case was found.

## 6. Front-end electronics, firmware and data formats

### Takeaway
For SiPM PET, PETsys TOFPET2 is the best documented ASIC to emulate (64 channels, 30 ps bins, about 500-600 kcps per channel). For PMT cameras, one ADC per tube at tens of MSPS into an FPGA is the realistic model, and OpenPET documents a complete open design. PETSIRD already has time blocks for bed motion, gantry motion and dead time, so it is the natural PET list-mode output.

### Cited Findings

ASICs:

| ASIC | Channels | Time | Energy | Rate per channel | Output | Power per channel | Source |
|---|---|---|---|---|---|---|---|
| PETsys TOFPET2 | 64 | 30 ps bins, 200 MHz clock | 10-bit charge integration or time over threshold | 500 or 600 kcps (both figures in the same slides) | 0.8 Gb/s | 4-9 mW | [AMICSA 2025](https://indico.esa.int/event/480/contributions/11168/attachments/6800/12336/6_Petsys_AMICSA2025_MSilveira.pdf) |
| PETsys TOFPET3 (prototype stage in 2025) | 64 + 4 sums | 7 ps rms, 480 MHz | 2 TDC + 1 QDC, configurable for LYSO, BGO, NaI, CsI | 3,000 kcps | 3.8 Gb/s | 8 mW | [AMICSA 2025](https://indico.esa.int/event/480/contributions/11168/attachments/6800/12336/6_Petsys_AMICSA2025_MSilveira.pdf) |
| Weeroc Petiroc 2A (deprecated) | 32 | 40 ps TDC bin | 10-bit ADC, 3,000 p.e. | not given | charge mux + 32 triggers | 6 mW | [CAEN](https://caen.it/products/petiroc-2a/) |
| FastIC+ | 8 | 24.4 ps bin | time over threshold | 3 M pulses/s | SLVS, Aurora 64/66, 80 Mb/s-1.28 Gb/s | 12.5 mW | [arXiv 2506.11655](https://arxiv.org/html/2506.11655v1) |

- CAEN names Radioroc 2, Liroc and Temporoc as replacements for Petiroc 2A — [CAEN](https://caen.it/products/petiroc-2a/)
- Measured CTR: TOFPET2 119 ps (2x2x3 mm), 183 ps (3x3x20 mm); 10.5 % energy resolution with LYSO — [AMICSA 2025](https://indico.esa.int/event/480/contributions/11168/attachments/6800/12336/6_Petsys_AMICSA2025_MSilveira.pdf). FastIC+ 85 ps (short LGSO), 130 ps (20 mm LYSO) — [arXiv 2506.11655](https://arxiv.org/html/2506.11655v1)
- TOFPET2 trigger logic (good for emulation): discriminator T1 (low threshold, gives the time) is delayed and ANDed with T2 (higher), and E (highest) validates. T1 alone is rejected as dark count without dead time. Threshold steps about 2.5, 15 and 20 mV per DAC unit; trigger delay 5.9 ns; four analog buffers per channel; 600 kcps maximum; two TDCs per channel — [arXiv 1908.05878](https://arxiv.org/pdf/1908.05878)
- PETsys chain: up to 1,024 channels per FEB/D-1k board, 16 boards = 16,384 channels, up to 131,072 with FEB/D-8k. Limits: 40 Mcps per front-end module, 100 Mcps per FEB/D, 230 Mcps per DAQ card. The clock and trigger module selects coincidences in firmware and cuts the data by at least 10 times. Output is channel, timestamp, charge; Python/C++ API — [AMICSA 2025](https://indico.esa.int/event/480/contributions/11168/attachments/6800/12336/6_Petsys_AMICSA2025_MSilveira.pdf)

OpenPET (Lawrence Berkeley Lab):
- 16-channel detector board, 0 to -0.8 V input, two 12-bit ADS5282 ADCs at 10-65 MSPS (typically 40), one FPGA with TDC; support board with three FPGAs (Nios II); 80 MHz system clock; time slice 100 ns (32-bit event words) or 200 ns (64-bit words); up to 4 singles per board per slice; coincidence unit takes 32 singles per slice (320 M words/s) from 8 detector units = 28 pairs; at most 448 coincidences per slice; board link 1,280 Mb/s; QuickUSB measured 330 Mb/s — [OpenPET developer guide](https://openpet-developers-guide.readthedocs.io/en/latest/specifications.html)
- The project says schematics, layouts, source code and instructions are public [search summary] — [PMC4841634](https://pmc.ncbi.nlm.nih.gov/articles/PMC4841634)
- Other FPGA material [search summaries]: 10 ps, 300 MS/s FPGA TDC for open PET — [EPFL](https://infoscience.epfl.ch/record/270432); FPGA carry-chain ADC for SiPM PET — [arXiv 2108.08002](https://www.arxiv.org/abs/2108.08002)

PETSIRD (Emission Tomography Standardization Initiative):
- Latest v0.13.3, 16 Nov (2026, inferred); v0.10 to v0.13 all in Aug-Nov, several not backward compatible; README still calls it a draft and "not complete" — [PETSIRD releases](https://github.com/ETSInitiative/PETSIRD/releases). The earlier example repository is Apache-2.0 — [PRDdefinition](https://github.com/ETSInitiative/PRDdefinition)
- Model written in yardl; generates C++ and Python; HDF5 or binary stream — [PETSIRD README](https://raw.githubusercontent.com/ETSInitiative/PETSIRD/main/README.md), [releases](https://github.com/ETSInitiative/PETSIRD/releases)
- Events: `SingleEvent {detectionBin, timeOffsetInTimeBlock (ps)}`, `CoincidenceEvent {detectionBins*2, tofIdx}`, also triple and quadruple — [Events.yml](https://raw.githubusercontent.com/ETSInitiative/PETSIRD/main/model/Events.yml)
- Time blocks: events (singles, prompts, delayeds), external signals (ECG, breathing), bed movement (rigid transform), gantry movement (one transform per module type), dead time (alive fractions), singles histograms — [Protocol.yml](https://raw.githubusercontent.com/ETSInitiative/PETSIRD/main/model/Protocol.yml)
- Readers: STIR 6.5.0 reads PETSIRD 0.12 with limits (one layer, one module type) — [STIR releases](https://github.com/UCL/STIR/releases); PyTomography reads PETSIRD — [PyTomography docs](https://pytomography.readthedocs.io/en/latest/)

### Inferences (rates to emulate)

| Stream | Calculation | Rate |
|---|---|---|
| SPECT head, normal | 10-20 kcps x 8 B | 0.1-0.2 MB/s |
| SPECT, limit | 600 kcps x 8 B | 5 MB/s |
| SPECT raw PMT waveforms | 60 PMT x 40 MSPS x 12 bit | 3.6 GB/s per head: keep inside the FPGA model |
| SPECT, PMT integrals in list mode | 600 kcps x (60 x 2 + 8) B | 77 MB/s |
| PET singles, AnyScan-size ring | 10-20 Mcps x 8 B (assumed rate) | 80-160 MB/s |
| PET singles, long axial | 150 Mcps x 8 B | 1.2 GB/s, 4.3 TB/h |
| PET coincidences, long axial | 4 Mcps x 8 B | 32 MB/s |

- Inject at three levels, so that firmware can be tested without a full analogue model: (A) sampled pulses for one block or a few PMTs, slow, for digital pulse processing; (B) digital hits (channel, time, charge) as an ASIC would send them, for energy, crystal look-up and coincidence firmware; (C) finished events for DAQ, histogram and motion firmware. Level B is the best default.
- An FPGA in simulation cannot run 10 Mcps in real time. Slow the source activity or play recorded bursts, and test the rate limits with short traces.
- No SPECT counterpart of PETSIRD was found. A simple own format (time, head, x, y, E, plus the same motion blocks) that mirrors PETSIRD is reasonable; DICOM NM for the finished projections.

### Gaps
- Citiroc 1A, Radioroc 2 and Liroc specifications, and TOFHIR, were not retrieved.
- OpenPET licence text, FPGA part numbers and current activity were not confirmed; the documented design is about ten years old.

## 7. Calibration, QC and NEMA validation targets

### Takeaway
The FDA 510(k) of the AnyScan gives a complete set of NEMA NU 1-2018 and NU 2-2018 limits for exactly this kind of machine. Use them as pass/fail tests for the simulated scanner.

### Cited Findings

SPECT, NEMA NU 1-2018 acceptance values — [FDA K253844](https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253844.pdf):

| Test (Tc-99m) | AnyScan UHP-60, 9.5 mm | AnyScan IQMAX 123 PMT, 9.5 mm | AnyScan TheraMAX, 15.9 mm | Symbia 6.7, 9.5 mm |
|---|---|---|---|---|
| Intrinsic FWHM CFOV / UFOV | 3.4 / 3.5 mm | 2.6 / 2.7 | 3.3 / 3.4 | 3.8 / 3.9 |
| Intrinsic FWTM CFOV | 6.6 mm | 5.1 | 6.5 | 7.5 |
| Differential linearity CFOV | 0.17 mm | 0.10 | 0.10 | 0.2 |
| Absolute linearity UFOV | 0.36 mm | 0.22 | 0.22 | 0.7 |
| Energy resolution | 9.5 % | 9.3 % | 9.3 % | 9.9 % |
| Integral uniformity CFOV / UFOV (uncorrected) | 2.5 / 3.3 % | 2.2 / 2.6 | 2.2 / 2.6 | 2.9 / 3.7 |
| Differential uniformity CFOV / UFOV | 2.0 / 2.2 % | 1.8 / 1.9 | 1.8 / 1.9 | 2.5 / 2.7 |
| Multiple window registration | 0.6 mm | 0.6 | 0.6 | 0.6 |
| Maximum count rate, 20 % window | >= 600 kcps | >= 600 | >= 600 | >= 310 |
| System FWHM at 10 cm, no scatter / scatter | 7.4 / 8.1 mm (LEHR-HS) | 7.3 / 8.0 | 7.4 / 8.1 | 7.5 / 8.3 (LEHR) |
| Planar sensitivity | 220 cpm/uCi | 220 | 244 | 202 |
| Reconstructed with scatter, FBP: centre / radial / tangential | 9.9 / 10.2 / 7.1 mm | 9.6 / 10.2 / 6.8 | 9.9 / 10.2 / 7.1 | 10.7 / 10.9 / 7.9 |
| Same, iterative | 4.6 / 4.5 / 3.4 mm | 4.5 / 4.3 / 3.1 | - | 5.8 / 5.0 / 4.1 |
| Head-to-head sensitivity variation | <= 5 % | <= 4 % | - | <= 5 % |

All resolution, linearity and uniformity values are upper limits.

PET, NEMA NU 2-2018 acceptance values for AnyScan — [FDA K253844](https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253844.pdf):
- Transverse FWHM < 5.2 / 5.5 / 6.4 mm at 1 / 10 / 20 cm; axial < 4.9 / 5.0 / 6.2 mm
- Sensitivity 5.0 cps/kBq at 435 keV lower threshold; scatter fraction at peak NECR <= 44 %; mean bias at peak NEC <= 6 %
- Image quality 4:1, contrast / background variability: 10 mm >= 15 % / < 9 %; 13 mm >= 30 / < 8; 17 mm >= 35 / < 7; 22 mm >= 50 / < 7; 28 mm >= 70 / < 5; 37 mm >= 85 / < 5
- PET/CT co-registration error <= 4 mm

Routine QC — [Swiss FOPH guideline V2.1, dated 20 Nov 2025](https://www.bag.admin.ch/dam/de/sd-web/xqx59QBsgo0N/Guideline_QA-of-cameras-in-nuclear-medicine.pdf):
- Uniform cylinder, SPECT (Tc-99m, 10-20 MBq/kg) and PET (F-18, 30-100 MBq): mean concentration within +/-10 % of truth, coefficient of variation below 15 %. Method: circular ROI larger than 5 cm on 12 slices, at least 2 cm from the edge.
- Acceptance tests follow NEMA NU 1-2018 (parts 2.1-2.4, 3.1, 3.3, 3.5, 4.1, 4.4, 4.5, 5.1, 6) and NU 2-2018. System alignment (centre of rotation) uses three Tc-99m or Co-57 point sources.
- NEMA NU 1-2023 exists and has no significant changes against 2018.
- User tests on SPECT with a teaching reference: daily peak and uniformity, weekly quantitative uniformity, sensitivity and centre of rotation [search summary] — [KCL](https://ehealth.kcl.ac.uk/tel/Nuclear-Medicine/quality-control_v1/04-02_gamma-cameras.html)
- PET spatial resolution under NU 2-2018 uses Na-22 point sources — [van Sluis 2019](https://jnm.snmjournals.org/content/60/7/1031)

### Inferences
- Order for building trust in the twin: (1) point source in air at 10 cm: sensitivity and FWHM; (2) flood: integral and differential uniformity before and after the correction map; (3) three point sources over 360 degrees: centre of rotation; inject a known offset and see that firmware finds it; (4) count-rate curve against the paralyzable law; (5) uniform cylinder +/-10 %; (6) NEMA image-quality phantom; (7) PET sensitivity line source, 70 cm scatter phantom, NECR curve; (8) cross-modality alignment with one phantom moved through SPECT, CT and PET.
- Virtual calibration sources needed: Tc-99m or Co-57 flood and points; Lu-177 or In-111 for the second energy peak and window registration; F-18 or Ge-68 cylinder and rotating line for PET normalisation; Na-22 points; Lu-176 self-activity for time and energy checks.

### Gaps
- Numeric tolerance for centre-of-rotation offset (0.5 pixel is often quoted) and daily uniformity action levels were not confirmed; the IAEA Human Health Series No. 6 PDF refused automated access (HTTP 402).

## 8. Recommended build path (inference only)

### Takeaway
Model the Mediso AnyScan layout (SPECT, CT, PET in line on one CAN-connected table) with public geometry, drive an analytic projector from simulated encoders, and inject digital hits into firmware.

### Cited Findings
- All facts used here are cited in sections 1-7.

### Inferences
1. Phantom and CT-derived mu-map, activity map, decay and time-activity.
2. PyTomography or parallelproj projector called with live head angle, radius, table position; Tc-99m LEHR first, check against 170 cpm/uCi and 7.4 mm.
3. Event synthesiser (Poisson, time-ordered) with energy, TOF and background.
4. Detector response at level B; optional level A for a single block or head.
5. Firmware: pulse processing, energy and position tables, coincidence sorter, dead-time counters, motion tags.
6. Output: PETSIRD for PET, own mirrored format for SPECT; reconstruct with PyTomography or STIR.
7. GATE 10 runs offline to make ARF, scatter and penetration tables for Lu-177, I-123 and I-131 and to check steps 2-4.

### Gaps
- Mechanical data (speeds, motors, brakes) of the SPECT gantry and shared table are not public; another source, such as service manuals or tenders, is needed.
