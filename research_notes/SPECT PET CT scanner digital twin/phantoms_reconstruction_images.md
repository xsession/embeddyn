# Phantoms, reconstruction, corrections and realistic images for a simulated SPECT/PET/CT

Checked 2026-12-31. Marks: **[S]** = seen only as a search-result extract, not in the full source. **[calc]** = own arithmetic. Statements under "Inferences" are engineering judgement, not sourced facts. Release dates and licences without [S] were read from the project repository or its API.

## Phantoms and patients: which can be used, and under what licence?

### Takeaway
A fully open, commercially usable set exists: analytic test phantoms written in-house, NIST/ICRU-44 tissue data, TotalSegmentator CT + labels (CC BY 4.0), real PET/CT patients (TCIA FDG-PET-CT-Lesions, defaced, now CC BY 4.0) and real CT projections (TCIA LDCT, chest and liver CC BY 4.0). XCAT and the ICRP phantoms are technically better for some tasks, but no public text granting commercial use or redistribution was found.

### Cited Findings

**Whole-body digital phantoms**
- XCAT (Duke): detailed male and female anatomy, thousands of structures, parameterised beating heart and breathing, cardiac motion/perfusion defects, and a program that outputs motion vectors. Requested through a Duke form or cvit-inquire@duke.edu. The page states neither price nor licence terms — [Duke CVIT XCAT](https://cvit.duke.edu/resource/xcat-phantom-program/)
- The XCAT Brain phantom (a separate product) is listed with an academic lab licence of $400 for the first year and $200/yr after; no commercial price [S] — [Duke CVIT brain phantom](https://cvit.duke.edu/resource/xcat-brain-phantom/)
- XCAT 3.0 is a personalised phantom library in voxel and mesh form [S] — [Duke CVIT XCAT 3.0](https://cvit.duke.edu/resource/xcat-3-0-personalized-phantom-library/)
- XCIST (BSD-3 code) distributes voxelised phantoms as per-material volume-fraction maps plus JSON, with thin-slab versions for quick tests — [xcist/phantoms-voxelized](https://github.com/xcist/phantoms-voxelized). The package is described as containing a set of XCAT phantoms [S] — [XCIST wiki](https://github-wiki-see.page/m/xcist/documentation/wiki/XCIST-and-CatSim)
- ICRP Publication 145 (adult mesh phantoms): electronic files are a supplementary zip on the ICRP page. The page carries "© 2020 ICRP. Published by SAGE" and no licence for the data — [ICRP 145](https://www.icrp.org/publication.asp?id=ICRP%20Publication%20145)
- The P145 files have folders for the adult female and male phantoms plus input for MCNP6, PHITS and Geant4 [S] — [ICRP webinar slides](https://icrp.org/admin/P145-Webinar_C-Choi.pdf)
- ICRP Publication 110 (voxel phantoms): the Geant4 example uses them "with the kind permission" of ICRP and downloads the data at build time, not from the source tree [S] — [Geant4 ICRP110 README](https://eic-code-browser.sdcc.bnl.gov/lxr/source/geant4/examples/advanced/ICRP110_HumanPhantoms/README)
- Digimouse (mouse atlas): CC BY-SA 4.0 [S] — [Digimouse licence](https://neuroimage.usc.edu/neuro/Digimouse_license)
- Zubal phantom: segmented images of two living men, distributed by Yale; no licence text found [S] — [Yale Zubal](https://noodle.med.yale.edu/zubal/)
- FDA pediatricIQphantoms: CC0 repository — [DIDSR/pediatricIQphantoms](https://github.com/DIDSR/pediatricIQphantoms)

**Open patient data**
- FDG-PET-CT-Lesions (TCIA): 900 subjects, 1,014 studies, one Siemens Biograph mCT. **Version 2 (2026-08-17)**: defaced images and clinical data CC BY 4.0 (419 GB); non-defaced images under NIH controlled access — [TCIA](https://www.cancerimagingarchive.net/collection/fdg-pet-ct-lesions/)
  - Conflict: the autoPET challenge page still says CC BY-NC [S] — [autoPET](https://autopet.grand-challenge.org/Dataset). TCIA is the primary and newer source, but the licence should be re-read for the exact version downloaded.
- LDCT-and-Projection-data (TCIA): 299 subjects (head, chest, abdomen) from Siemens Definition Flash and GE Lightspeed VCT, **raw projections plus geometry** in open DICOM-CT-PD format, full dose and simulated low dose (25% head/abdomen, 10% chest), with FBP images. Chest, liver, phantom and clinical data CC BY 4.0; head under controlled access; 1.29 TB in all, phantom part only 1.8 GB — [TCIA](https://www.cancerimagingarchive.net/collection/ldct-and-projection-data/)
- TotalSegmentator CT dataset v2.0.1: 1,228 CT images, 117 structures, CC BY 4.0, 23.6 GB; a 102-subject subset exists — [Zenodo](https://zenodo.org/records/10047292)
- TotalSegmentator software: code Apache-2.0; the `total` task (117 CT classes) is open for any use. Extra tasks (tissue_types, heartchambers_highres, coronary_arteries, brain_structures, appendicular_bones and others) need a licence, free only for non-commercial use — [GitHub](https://github.com/wasserth/TotalSegmentator). Newest tag seen: v3.0.1 — [tags](https://github.com/wasserth/TotalSegmentator/tags)
- PyTomography SPECT tutorial data: real raw SPECT projections (keywords Lu-177, Ac-225; several scanners), CC BY 4.0, 1.4 GB — [Zenodo 15314460](https://zenodo.org/records/15314460)
- SlicerSPECTRecon tutorial data: Lu-177-PSMA patient projections (two beds) + CT, and a SIMIND Jaszczak simulation; licence not seen [S] — [Zenodo 14172228](https://zenodo.org/records/14172228)
- Lu-177 cylinder and NEMA sphere phantom on 13 clinical SPECT/CT systems in 8 Belgian hospitals; licence not seen [S] — [Zenodo 17897044](https://zenodo.org/records/17897044)
- Michigan Lu-177 DOTATATE set: Siemens Intevo projections and mu-maps, four time points; licence not seen [S] — [Deep Blue](https://deepblue.lib.umich.edu/data/concern/data_sets/xp68kg44x?locale=en)

**Tissue composition**
- NIST Table 2 lists ICRU-44 tissue compositions and densities, e.g. lung tissue 1.05, soft tissue 1.06, adipose 0.95, cortical bone 1.92 g/cm3 (Ca 22.5%, P 10.3% by weight) — [NIST](https://physics.nist.gov/PhysRefData/XrayMassCoef/tab2.html)

**Activity and motion**
- GATE 10 builds an activity image from label volume + activity-per-label (`voxelized_source`), aligns it to the CT, and takes a list of CT images for breathing and a list of rotation matrices for gantry motion — [GATE 10 part I](https://arxiv.org/html/2507.09842v2)

### Inferences
- Suggested patient recipe with clean licences: TotalSegmentator CT → HU-to-material + label map → activity map from a per-organ uptake table (published SUV/%ID values, with random spread) → inserted lesions (spheres or grown blobs) → breathing by a parametric displacement field (diaphragm shift decaying with height). Texture inside organs comes from the CT, which avoids the "cartoon" look of label-only phantoms.
- The NIST lung density (1.05) is for lung tissue, not inflated lung. The density must come from the CT (HU), with the table giving composition only.
- Alternative activity map: a real PET image from the CC BY set, denoised and sharpened. It looks real, but it already contains one scanner's blur and noise, so it understates resolution loss when scanned again. Good for demos, not for quantitative validation.
- Write NEMA IEC body, Jaszczak, ACR-CT-like, Catphan-like and Shepp-Logan phantoms as analytic shapes in the project itself (geometry is simple; avoid the trade names in product labels). Analytic shapes allow supersampled edges, so MTF is not limited by the voxel grid.
- Treat XCAT and ICRP 110/145 as optional user-supplied plug-ins (the user obtains the files). Never bundle them without written permission.
- Phantoms bundled with XCIST derived from XCAT may carry terms other than BSD-3; check before use.

### Gaps
- XCAT commercial price/terms and ICRP data terms: not public on the pages read. Ask Duke and ICRP in writing.
- MIDA / IT'IS Virtual Population commercial terms were not established. CC BY-SA consequence for Digimouse derivatives needs legal reading.
- Organ uptake table per tracer (FDG, Tc-99m MDP, Tc-99m sestamibi, Lu-177) was not collected here.
- NEMA IEC and Jaszczak dimensions were not re-verified from a primary source.

## Which reconstruction software fits?

### Takeaway
Use TIGRE or LEAP for CT (both permissive, both helical and GPU), PyTomography for SPECT (MIT, published V100 timings) and parallelproj + STIR for TOF PET (Apache-2.0). ASTRA is technically strong but GPL-3.0; SIRF as distributed is GPL-2.

### Cited Findings

| Tool | Newest release | Licence | GPU | Relevance |
|---|---|---|---|---|
| [ASTRA](https://github.com/astra-toolbox/astra-toolbox) | 2.6.0, 2026-12-18 | GPL-3.0 | CUDA | 3D ops 2–3x faster and ~30% less memory in 2.6.0 ([NEWS](https://github.com/astra-toolbox/astra-toolbox/blob/master/NEWS.txt)) |
| [TIGRE](https://github.com/CERN/TIGRE) | 3.4.0, 2026-12-14 | BSD-3 | CUDA, multi-GPU | cone, fan, parallel, **helical, curved detectors; geometry defined per projection**; Python + MATLAB; volumes larger than GPU memory |
| [LEAP](https://github.com/LLNL/LEAP) | latest GitHub release v1.26, 2024-12-14; commits to 2026-11 | MIT | CUDA, multi-GPU, CPU | **helical FBP**, arbitrary source/detector shifts, non-uniform angles, ring removal, not limited by GPU memory, PyTorch ([features](https://github.com/LLNL/LEAP/blob/main/LEAP_features.md)) |
| [CIL](https://github.com/TomographicImaging/CIL) | 26.0.0, 2026-06-17 | Apache-2.0 | via ASTRA/TIGRE | regularised iterative CT, centre-of-rotation correctors, `Cone3D_Flex` ([changelog](https://github.com/TomographicImaging/CIL/blob/master/CHANGELOG.md)) |
| [RTK](https://github.com/RTKConsortium/RTK) | 3.0.0, 2026-12-01 | Apache-2.0 | CUDA | cone-beam; 3.0.0 has a **CUDA version of Zeng's SPECT projector with collimator/detector resolution** ([release](https://github.com/RTKConsortium/RTK/releases/tag/v3.0.0)) |
| [STIR](https://github.com/UCL/STIR) | 6.5.0, 9–10 Nov 2026 | mostly Apache-2.0 | partly (parallelproj, some CUDA) | PET + SPECT, TOF, scatter; see below |
| [SIRF](https://github.com/SyneRBI/SIRF) | 3.10.1, 2026-06-18 (SuperBuild 3.10.2, 2026-09-14) | 99% Apache-2.0, but "currently licensed under the GPL v2" because of external libraries ([LICENSE](https://github.com/SyneRBI/SIRF/blob/master/LICENSE.txt)) | through engines | Python layer over STIR etc. |
| [CASToR](https://www.castor-project.org/) | 3.2 on home page (a packaged 3.2.1 is reported [S]) | GPL-3 [S] | none mentioned | PET, SPECT, CT; scatter and randoms must be pre-computed in the data file |
| [PyTomography](https://github.com/PyTomography/PyTomography) | 4.1.0, 2026-12-15 | MIT | PyTorch | SPECT and listmode/sinogram TOF PET |
| [parallelproj](https://github.com/KUL-recon-lab/libparallelproj) | 3.1.0, 2026-12-08 | Apache-2.0 | CUDA + CPU | TOF/non-TOF PET projectors (repository moved from gschramm/parallelproj) |
| [GATE 10 / opengate](https://github.com/OpenGATE/opengate) | 10.1.2, 2026-11-10 | LGPL-3.0 | see compute section | Monte Carlo reference, not reconstruction |

- STIR licence detail: Apache-2.0 except `FourierRebinning.cxx` (LGPL-2.1 + PARAPET); if that file is used, treat all as LGPL-2.1 — [STIR LICENSE](https://github.com/UCL/STIR/blob/master/LICENSE.txt)
- STIR 6.5: TOF for block and generic scanners, dead-time correction for Siemens mMR, initial PETSIRD 0.12 list-mode reading, GATE-ROOT support for block scanners, and a fix for inconsistent SPECT projector pairs — [STIR 6.5 notes](https://github.com/UCL/STIR/blob/master/documentation/release_6.5.htm)
- PyTomography: parallel-collimator SPECT with depth-dependent collimator response, TEW scatter, HU-to-mu table; TOF single-scatter simulation for PET; reads DICOM, SIMIND and GATE; OSEM, BSREM, KEM. Not supported per the paper: pinhole/converging SPECT, CT — [PyTomography paper](https://arxiv.org/html/2309.01977v6)
- RTK geometry: nine parameters per projection (gantry, out-of-plane and in-plane angles, source offsets X/Y, projection offsets X/Y, source–isocentre and source–detector distances). Cylindrical detector only in some projectors. Helical is not described — [RTK geometry](https://docs.openrtk.org/en/latest/documentation/docs/Geometry.html)
- FreeCT_wFBP is a GPU weighted-FBP program for multi-slice helical fan-beam CT; its former repository no longer resolves normally and the licence was not confirmed [S] — [paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC4769265)
- An open Python add-on for helical Katsevich reconstruction on ASTRA was presented in 2025; licence not seen [S] — [short paper](https://visielab.uantwerpen.be/sites/default/files/dir2025-shortpaper-p_paramonov-we3a3.pdf)

### Inferences
- CT: start with TIGRE because its geometry vectors are per projection (needed to inject machine errors) and BSD-3 suits a commercial product. Keep LEAP as a second engine; reconstructing with a different projector from the one that made the data also avoids the "inverse crime".
- LEAP's GitHub "latest release" is old while commits are recent; pin a commit.
- GPL tools (ASTRA, CASToR, SIRF binary) can still be used as separate, user-installed processes; linking them into a shipped product needs a licence decision. CIL is Apache-2.0, but its ASTRA plug-in brings in GPL code.
- SPECT: PyTomography first; STIR or RTK 3.0 as cross-check. PET: parallelproj for projection and OSEM; STIR for scatter estimation and normalisation handling.
- FreeCT is a reference for theory only, not a dependency.

### Gaps
- Accuracy of TIGRE/LEAP helical FBP at a clinical pitch with 64+ rows was not found; test with the TCIA LDCT phantom projections against the supplied FBP images.
- Neither documentation set was read deeply enough to confirm curved detector **and** helical FBP in the same call. This is the main CT technical risk.

## Corrections: attenuation, scatter, randoms, dead time, resolution, motion, registration

### Takeaway
Every correction has an established open method, and each needs its own simulated input (energy windows, delayed events, live time, table position). The twin should generate those inputs and let the reconstruction apply the correction, so that a missing or wrong input leaves the correct error in the image.

### Cited Findings
- **HU to mu at 511 keV** (Carney 2006): mu = 9.6e-5 x (HU + 1000) cm-1 below about 50 HU, and a x (HU + 1000) + b above, with a and b dependent on kVp. Errors of almost 40% in dense bone at 80 kVp are resolved by using kVp-specific values [S, abstract] — [OSTI record](https://www.osti.gov/biblio/20775136)
- Using 0.096 cm-1 for water (narrow beam) overestimated measured soft-tissue mu; 0.093 cm-1 reduced the bias [S] — [EJNMMI 2002](https://link.springer.com/article/10.1007/s00259-002-0796-3)
- Bilinear scaling also works at 140 keV for soft tissue in SPECT/CT [S] — [PMC5262384](https://pmc.ncbi.nlm.nih.gov/articles/PMC5262384)
- **Scatter**: TEW (SPECT) and TOF SSS (PET) are in PyTomography — [paper](https://arxiv.org/html/2309.01977v6). GPU Monte Carlo can give scatter: MCGPU-PET produced a fully 3D scatter sinogram with 10 million coincidences in 13 s — [MCGPU-PET](https://github.com/DIDSR/MCGPU-PET)
- **Resolution recovery**: a 1D-convolution + rotation collimator model doubles GPU speed over 2D convolution with nearly identical images; code in SPECTPSFToolbox [S] — [arXiv 2409.03100](https://arxiv.org/html/2409.03100v2)
- **Dead time**: GATE 10's dead-time and pile-up digitizers were still "in development" in the paper — [GATE 10 part I](https://arxiv.org/html/2507.09842v2)
- **Misregistration, SPECT/CT**: a 7 mm (1 pixel) shift gave up to 15% change in regional heart activity in a phantom; mean clinical misregistration 8.6 ± 3.8 mm in 105 patients [S] — [JNM](https://jnm.snmjournals.org/content/48/7/1090), [PubMed 15471824](https://pubmed.ncbi.nlm.nih.gov/15471824/) (search extract did not state which source holds which figure)
- **Misregistration, PET/CT (Rb-82)**: 1 cm simulated shifts lowered depicted uptake by up to 19% (septal wall, x), 18% (lateral, y) and 15% (anterior, z) [S] — [JNM 2007;48:1090 or TUM copy](https://campar.in.tum.de/pub/martinezmoeller2007cardiacpetct/martinezmoeller2007cardiacpetct.pdf) (attribution to be checked)
- **Pallet sag**: six scanners, including one PET/CT, sagged about 0.7–6.6 mm, varying with body region, maker and even between couches of one model [S] — [Wu et al. 2006 abstract](https://katalog.lib.cas.cz/KNAV/EdsRecord/edsair,edsair.doi...........b1dddb3b3a07aa0f4962f5259a38d918). CT-linac couch: about 2 mm between positions, 3.5 mm at 110 kg [S] — [AAPM 2022](https://w4.aapm.org/meetings/2022AM/programInfo/programAbs.php?aid=64944)
- Extrapolating sag from the CT position to the PET position needs patient weight and its distribution, which vary greatly [S] — [US 8511894](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/8511894)

### Inferences
- Minimum model per modality (y = expected counts before Poisson noise):
  - CT: I = I0(mA, kV, view time, bowtie) x sum over energies of S(E) exp(-line integral), + scatter, then Poisson noise, electronic noise, gain/offset per detector pixel, afterglow. Reconstruct after air normalisation and water beam-hardening correction.
  - SPECT: y = decay(t) x live-time fraction x (attenuated, depth-blurred projection) + scatter, per energy window. TEW: scatter ≈ (C_low/W_low + C_high/W_high) x W_peak / 2.
  - PET: y = normalisation x attenuation x projection + scatter + randoms; randoms per pair = 2 x tau x S1 x S2 (tau = half of a 2-tau window), estimated from delayed or singles data.
- Decay must use the real start time and duration of each view/bed from the controller clock; a clock error between dose calibrator and scanner then becomes an SUV error.
- Registration model: transform between modalities = nominal table offset + (measured minus true position) + sag(z extension, load) + tilt. Reconstruct with what the controller *believes*, and place the phantom where it *really is*. Fusion error then follows without special code.
- ESSE scatter was not found in PyTomography's paper; TEW plus an occasional Monte Carlo scatter estimate is enough for a first version.

### Gaps
- No peer-reviewed sag table by weight for a tri-modality system. Use a cantilever model with parameters set to stay inside the 0.7–6.6 mm range.
- Values of a and b per kVp must be taken from the Carney paper itself.
- NEMA registration tolerance not found.

## How to put machine behaviour into the projections so that controller bugs give the right artefact

### Takeaway
Keep two geometries for every view: the **true** one from the mechanics model (used by the forward projector) and the **reported** one from the controller (used by reconstruction). Artefacts then arise from physics instead of being painted on. TIGRE, RTK and LEAP all allow per-view geometry.

### Cited Findings
- Per-projection geometry is available in [TIGRE](https://github.com/CERN/TIGRE), [RTK](https://docs.openrtk.org/en/latest/documentation/docs/Geometry.html) (nine parameters) and [LEAP](https://github.com/LLNL/LEAP/blob/main/LEAP_features.md) (arbitrary shifts, non-uniform angles)
- **Ring**: a miscalibrated or defective detector element in third-generation CT gives rings centred on the rotation axis [S] — [Radiopaedia ring](https://radiopaedia.org/articles/1988)
- **Windmill** (helical): too coarse z sampling with several rows crossing the plane; grows with pitch, falls with thicker slices [S] — [Radiopaedia windmill](https://radiopaedia.org/articles/72190)
- **Encoder jitter**: encoders vibrate during gantry rotation and view triggers derived from them cause image artefacts; counts per turn often do not divide evenly into views [S] — [US 6574301](https://patents.google.com/patent/US6574301). A fixed encoder angle offset gives a rotated image unless corrected [S] — [US 7012986](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/7012986). Gantry speed disturbance is dominated by imbalance that depends on angle [S] — [US 6866419](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/6866419) (patent attribution to be checked)
- A model of detector lag and gantry motion during each view exists [S] — [arXiv 1805.11631](https://arxiv.org/pdf/1805.11631)
- **SPECT centre of rotation**: tuning-fork artefacts appear from an error of 0.5 pixel (128 matrix); a typical QC limit is mean offset < 0.4 pixel and range < 1.0 pixel [S] — [JNM 1988](https://jnm.snmjournals.org/content/jnumed/29/8/1393.full.pdf), [KCL QC guide](https://ehealth.kcl.ac.uk/tel/Nuclear-Medicine/quality-control_v1/04-08_gamma-cameras.html). Main causes are mechanics and collimator–detector alignment, and it changes with rotation radius [S] — [SPECT guideline](https://richtlijnendatabase.nl/gerelateerde_documenten/f/17299/SPECT%20Gamma%20Camera.pdf)
- **Artefact atlases (IAEA)**:
  - Quality Control Atlas for Scintillation Camera Systems, 2003: about 250 images with cause and remedy, including centre-of-rotation offset [S] — [Pub1141](https://www-pub.iaea.org/MTCD/Publications/PDF/Pub1141_web.pdf)
  - SPECT/CT Atlas of Quality Control and Image Artefacts, Human Health Series 36, 2019 [S] — [P1860](https://www-pub.iaea.org/MTCD/Publications/PDF/P1860_web.pdf)
  - PET/CT Atlas on Quality Control and Image Artefacts, Human Health Series 27, 2014 [S] — listed on [iaea.org](https://www.iaea.org/node/67889)
  - Quality Assurance for SPECT Systems, Human Health Series 6, 2009 [S] — [Pub1394](https://www-pub.iaea.org/MTCD/Publications/PDF/Pub1394_web.pdf)
- XCIST CatSim models the CT chain and had its focal-spot and detector-lag models tuned to a 64-row clinical scanner [S] — [PMC10922964](https://pmc.ncbi.nlm.nih.gov/articles/PMC10922964/)

### Inferences
Expected mapping, to be used as automatic tests (compare qualitatively with the atlases):

| Machine/controller fault | Where it enters | Expected image effect |
|---|---|---|
| Constant gantry angle offset | true ≠ reported angle | whole image rotated; CT–PET–SPECT misregistration |
| Random angle jitter | per view angle | blur and streaks, growing with radius |
| Lost or duplicated encoder counts | angle drift, end mismatch | streaks/double edges near start angle |
| Speed ripple | view time and angle blur | azimuthal blur, density bands |
| Table speed or position error | true z per view | helical distortion, wrong length; steps between PET beds; fusion shift |
| Sag not compensated | true y per position | vertical fusion shift, wrong attenuation at lung/diaphragm |
| mA drop, tube arc | I0 per view | noise streaks; dark/light streaks if the reference channel misses it |
| kV error | spectrum | HU shift, cupping, wrong mu-map, wrong SUV |
| Dead or drifting CT channel | gain/offset per channel | ring (partial fault gives an arc) |
| Late shutter/collimator | view mask, z-profile | missing views, extra dose, shading |
| SPECT head radius or sag error | detector distance and shift | blur, tuning fork/ring |
| SPECT PMT gain drift | energy and position map | cold/hot areas, rings, wrong scatter subtraction |
| PET block lost | crystal efficiency = 0 | diagonal gaps in sinogram, streaks and low-count wedge |
| PET timing offset or wide window | TOF bin, randoms | blur along lines, bias, more noise |
| Wrong clock/decay time | scale factor | uniform SUV error |

- Data contract between controller simulation and image chain — one record per view or per event block: timestamp, true angle, encoder angle, true/encoder table z and y, focal-spot position, kV, mA, exposure time, filter/collimator state, detector health map, live time. This is the central interface to design first.
- Rates differ: motion is simulated in controller real time; the images are computed afterwards from the log. Real-time CT raw data is not needed for controller testing.
- Angle blur within a view: average 3–5 sub-angles in the forward projector.

### Gaps
- No open paper with quantitative tolerance curves for helical table-speed error or encoder jitter was found; the twin can produce these itself.
- The IAEA PDFs were not opened (P1860 fetch refused), so page references and tolerances are not confirmed.

## Realism criteria and validation

### Takeaway
"Realistic" should mean measured agreement in HU, noise texture (NPS), resolution (MTF/TTF), contrast recovery and count statistics, not appearance. Published CT simulators reach differences of a few percent or less. AI denoising can make images look better while lowering diagnostic performance.

### Cited Findings
- AAPM Report 233 (2019) defines CT tests: noise magnitude, NPS, non-uniformity, MTF/TTF and task-based detectability, also for iterative reconstruction [S] — [AAPM RPT 233](https://www.aapm.org/pubs/reports/RPT_233.pdf)
- ACR CT phantom limits (HU): polyethylene -107 to -84, water -7 to +7, acrylic +110 to +135, bone 850 to 970, air -1005 to -970 [S] — [ACR, revised 2022](https://accreditationsupport.acr.org/support/solutions/articles/11000056197-phantom-testing-ct-revised-11-9-2022-)
- Benchmark for a good CT twin: DukeSim against a SOMATOM Force: average differences 0.38% noise magnitude, 6.31% noise texture, 0.43% spatial resolution, -9 HU contrast [S] — [PMC8552241](https://pmc.ncbi.nlm.nih.gov/articles/PMC8552241). DukeSim combines ray tracing for the primary beam with Monte Carlo for scatter [S] — [PMC6598436](https://pmc.ncbi.nlm.nih.gov/articles/PMC6598436)
- PET target values, Siemens Biograph Vision: TOF 210–215 ps, resolution 3.6/3.5 mm (transverse/axial, 1 cm), sensitivity 16.4 kcps/MBq, contrast 77.2–89.8% [S] — [PubMed 30630944](https://www.pubmed.gov/30630944/)
- Long-axial Vision Quadra (NU 2-2018): 3.3/3.4/3.8 mm, 228–230 ps, sensitivity 83–176 cps/kBq depending on acceptance [S] — [JNM 2022](https://jnm.snmjournals.org/content/63/3/476)
- SPECT target: LEHR sensitivity 202 cpm/µCi at 10 cm for Symbia Intevo; claimed quantitative accuracy ≤ 5% (vendor data) [S] — [Siemens](https://www.siemens-healthineers.com/en-us/molecular-imaging/spect-ct-scanners/symbia-intevo)
- PyTomography agreed with STIR, vendor software and CASToR within about 1–2% or nearly identically — [paper](https://arxiv.org/html/2309.01977v6)
- **AI risk**: a denoiser for myocardial perfusion SPECT improved fidelity metrics, but defect detection (ROC) did not improve and often became worse [S] — [arXiv 2303.02110](https://arxiv.org/pdf/2303.02110)
- The DREAM report on hallucinations in nuclear medicine finds no agreed definition and recommends image-level, dataset-level and task-based checks [S] — [arXiv 2506.13995](https://arxiv.org/pdf/2506.13995)
- GATE 10 supports GAN photon sources and learned detector response (ARF): image generation more than 100x faster, but a cGAN must be trained per CT and an ARF per detector — [GATE 10 part I](https://arxiv.org/html/2507.09842v2)

### Inferences
- Proposed acceptance list for the twin: (1) water 0 ± 7 HU and all ACR inserts in range; (2) MTF50 and NPS peak within 10% of the target scanner; (3) noise falls as 1/sqrt(mAs); (4) SPECT planar resolution against distance within 5% of collimator theory; (5) uniform cylinder ± 5% in SPECT and PET; (6) sphere recovery inside the published range of the target scanner; (7) CT–PET–SPECT point-source registration < 1 mm in the fault-free state; (8) each fault in the table above gives its expected artefact and nothing with the fault off.
- Best real-data test: feed the TCIA LDCT phantom projections and the SPECT tutorial projections through the same reconstruction code, then compare simulated with real NPS.
- Never use a generative network to produce the final image in this product. It would hide or invent artefacts, which defeats controller testing. Learned surrogates are acceptable for scatter only, because scatter is smooth and can be checked against Monte Carlo.
- Images should carry a "simulated, not for diagnosis" mark in pixels and in DICOM.

### Gaps
- NEMA NU 1 / NU 2 standard texts are paid documents and were not read. SPECT resolution (LEHR at 10 cm) and sphere recovery values not confirmed.

## What is feasible on one 16 GB V100-class GPU, 12 threads, 32 GB RAM?

### Takeaway
Analytic projection and reconstruction of all three modalities is feasible in seconds to minutes per study. Full Monte Carlo of a whole patient is not an interactive tool; use it for scatter kernels and validation. The most important warning is software: current CUDA 13 and coming PyTorch releases no longer support Volta (V100).

### Cited Findings

**V100 software support**
- CUDA 13.x does not support compute capability below Turing (sm_75). PyTorch dropped Volta from CUDA 12.8 builds in 2.11 and will stop publishing CUDA 12.6 wheels in 2.15, so **PyTorch 2.14 is the last release with official V100 wheels** [S] — [PyTorch notice](https://dev-discuss.pytorch.org/t/notice-cuda-12-6-wheels-will-no-longer-be-published-from-pytorch-2-15-drops-maxwell-pascal-volta/3432), [2.11 notice](https://dev-discuss.pytorch.org/t/dropping-volta-support-from-cuda-12-8-binaries-for-release-2-11/3290)

**Published run times**
- SPECT on a **Tesla V100** (PyTomography; 6 CPUs, 112 GB RAM): clinical OSEM 4 iterations/6 subsets 10.6 s; BSREM 40/6 90.4 s. Validation case 5.4 s against 51,542 s in STIR. PET from GATE data: 118 s against 910 s for CASToR on CPU (different machines); high-count listmode OSEM 1,525 s — [paper](https://arxiv.org/html/2309.01977v6)
- PET on RTX 3090 (parallelproj 1.5; 215x215x71 voxels; 415 x 272 x 1292 bins; 29 TOF bins): forward + back for 1 of 34 subsets 0.025 s non-TOF, 0.21 s TOF. Full listmode TOF OSEM iteration (34 subsets, 40 million events) 0.60 s on GPU, 23.8 s on CPU — [parallelproj paper](https://arxiv.org/html/2212.12519v2)
- CT: TIGRE notes give about 1 s for back-projecting 512^3 from 500 views of 1000^2 (GPU not named) [S] — [Tune TIGRE](https://www.github.com/CERN/TIGRE/blob/master/Frontispiece/Tune_TIGRE.md)
- CT simulation: DukeSim 2–3 minutes per rotation on 4 GPUs [S] — [Duke](https://scholars.duke.edu/publication/1362760)
- PET Monte Carlo: MCGPU-PET, public domain/CC0. **Conflict**: the repository says up to 1 million coincidences/s — [README](https://github.com/DIDSR/MCGPU-PET); the PubMed abstract and dataset text say more than 100 million/s, with 6,382 million trues + 731 million scatters of a NEMA IQ phantom in 54 s [S] — [Mendeley Data](https://data.mendeley.com/datasets/k5x2bsf27m). Plan with the lower figure until measured.
- MCGPU-PET does not simulate positron/electron tracks — [README](https://github.com/DIDSR/MCGPU-PET)
- SPECT Monte Carlo: GATE 10 free-flight about 50x faster than analogue — [GATE 10 part I](https://arxiv.org/html/2507.09842v2). GGEMS (GPL, OpenCL) 18–27x faster than GATE for SPECT; documented version v1.2 [S] — [2016 paper](https://pubmed.ncbi.nlm.nih.gov/27163656/), [repository](https://github.com/GGEMS/ggems). SIMIND 8.0 is a Fortran code with downloads for Windows, macOS and Linux; licence not stated in what was read [S] — [SIMIND](https://simind.blogg.lu.se/downloads)
- No absolute GATE 10 throughput is given in either GATE 10 paper — [part II](https://arxiv.org/html/2507.09840v2)

### Inferences
Data volumes [calc]:

| Item | Assumption | Size |
|---|---|---|
| CT raw | 64 rows x 900 channels x 1000 views/turn, 16 bit | 115 MB per turn |
| CT body scan | 1 m, 40 mm collimation, pitch 1 = 25 turns | 2.9 GB (5.8 GB float32) |
| CT volume | 512 x 512 x 800 float32 | 0.84 GB |
| SPECT | 128 x 128 x 120 views x 3 windows, 16 bit | 12 MB per bed |
| PET non-TOF sinogram | 415 x 272 x 1292 | 146 M bins = 0.58 GB float32 |
| PET TOF sinogram | x 29 | 4.2 G bins = 8.5 GB 16 bit, 17 GB float32 |
| PET listmode | 40 M events x 10 byte | 0.4 GB per bed |

- A TOF sinogram in float32 does not fit in 16 GB. Use listmode or process subset by subset.
- CT must be processed in z-blocks because 32 GB RAM and 16 GB GPU are shared with phantom data.
- Rough expectation (not measured): CT forward projection with 5–10 energy bins (or 2–3 basis materials projected once, then combined per energy) seconds to a few minutes; SPECT bed about 10 s; PET bed under 1 minute plus scatter. Project materials, not energies: the cost then does not grow with the number of energy bins.
- Freeze a software set for V100: CUDA 12.x, PyTorch ≤ 2.14, and build TIGRE/LEAP/parallelproj from source for sm_70 when needed. Check that each new release still compiles there. Keep a CPU fallback for small demo matrices.
- Run one GPU job at a time.

### Gaps
- No published helical 64-row FBP time on a V100. No measured timing was made here (web research only).
- The CUDA/driver limits come from forum notices seen as search extracts; read the notices before pinning.

## Visualisation

### Takeaway
All main web viewers are permissively licensed and active. NiiVue is the shortest route to a fused three-modality view inside an existing web application; Cornerstone3D/OHIF when DICOM workflow matters.

### Cited Findings
- [NiiVue](https://github.com/niivue/niivue): BSD-2-Clause, TypeScript, 0.69.0 (2026-05-20)
- [vtk.js](https://github.com/Kitware/vtk-js): BSD-3-Clause, v38.3.8 (2026-12-27)
- [Cornerstone3D](https://github.com/cornerstonejs/cornerstone3D): MIT, v5.29.8 (2026-12-17)
- [OHIF Viewer](https://github.com/OHIF/Viewers): MIT, v3.14.0 (2026-12-17)
- [3D Slicer](https://github.com/Slicer/Slicer): desktop, own BSD-style licence with contribution terms ([License.txt](https://github.com/Slicer/Slicer/blob/main/License.txt))
- PyTomography has a Slicer extension in development per its paper — [paper](https://arxiv.org/html/2309.01977v6); tutorial data for it exist on [Zenodo](https://zenodo.org/records/14172228) [S]

### Inferences
- NiiVue: overlay of several volumes with separate colour maps suits CT grey + PET hot + SPECT cool, from NIfTI files written by the Python chain. Feature behaviour is from general knowledge and should be tried first.
- Also write DICOM (CT, PT, NM objects) so that OHIF, Slicer and clinical tools can open the result; this is a separate work item.
- Show, next to the images, the raw sinogram and the difference between true and reported geometry. For controller debugging this is more useful than the image alone.

### Gaps
- Browser memory limits for a 512 x 512 x 800 CT plus two overlays were not researched.

## Recommended chain from phantom to CT, SPECT and PET images

### Takeaway
One phantom, one machine log, three analytic forward models with noise, three open reconstructions, one fused view; Monte Carlo only for scatter and checking. All default parts are permissively licensed.

### Cited Findings
- Licence, version and speed facts for each part are cited in the sections above. Key ones: [TIGRE BSD-3](https://github.com/CERN/TIGRE), [LEAP MIT](https://github.com/LLNL/LEAP), [PyTomography MIT](https://github.com/PyTomography/PyTomography), [parallelproj Apache-2.0](https://github.com/KUL-recon-lab/libparallelproj), [STIR mostly Apache-2.0](https://github.com/UCL/STIR/blob/master/LICENSE.txt), [MCGPU-PET CC0](https://github.com/DIDSR/MCGPU-PET), [XCIST BSD-3](https://github.com/xcist/main), [GATE 10 LGPL-3.0](https://github.com/OpenGATE/opengate)
- XCIST/CatSim's last tagged release is 1.0.0 (2023-12-19), with commits to 2026-05 — [xcist/main](https://github.com/xcist/main)

### Inferences
1. **Phantom**: labels + density + materials (ICRU-44) + activity + optional motion field. Start with analytic cylinder/spheres, then a TotalSegmentator CT.
2. **Machine log** from the controller simulation: true and reported state per view (contract above).
3. **Forward projection with the true geometry**: CT material-basis ray tracing (LEAP or TIGRE) with spectrum, bowtie, focal spot; SPECT rotate-and-blur (PyTomography); PET TOF projector (parallelproj).
4. **Add** scatter (smooth kernel first, Monte Carlo later), randoms, dead time, decay, detector gain/energy errors, then Poisson and electronic noise. Fixed random seed for repeatable tests.
5. **Pre-processing as in a real scanner** with the *calibration tables held by the controller*, not the true values.
6. **Reconstruct with the reported geometry**: CT helical FBP → HU → mu-maps for 140 keV (or other isotope) and 511 keV → SPECT OSEM with attenuation, TEW and resolution model → PET TOF-OSEM with attenuation, randoms, scatter, normalisation.
7. **Fuse** by reported table position; show in NiiVue; export DICOM.
8. **Validate** with the acceptance list; compare artefacts with the IAEA atlases.

Order of work: (a) 2D fan-beam CT slice with true/reported angle split — it already shows ring, jitter and offset faults; (b) SPECT with centre-of-rotation fault; (c) axial cone-beam then helical CT; (d) non-TOF PET, then TOF; (e) fusion with sag; (f) breathing motion; (g) Monte Carlo cross-check. Use a finer grid and a different projector in the forward step than in reconstruction.

Main risks: helical multi-row FBP quality; V100 leaving mainstream CUDA/PyTorch support; phantom licences; believing "nice" images that were never compared with measured NPS/MTF.

### Gaps
- No single open project was found that joins controller firmware, mechanics and all three modalities to image output; this statement rests on a limited search, not a systematic one.
- Many performance and QC figures marked [S] should be opened at the source before they are quoted in a final document.
