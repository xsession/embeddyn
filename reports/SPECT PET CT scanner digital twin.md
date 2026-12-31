# Build the scanner twin from motion to image

**It is feasible, and embeddyn already has most of the mechatronic half; what it lacks is the whole imaging half.** Motors, encoders, CANopen, emulated controllers, FPGA models, a CT gantry with table axes, and a SPECT body-contour loop with real firmware exist, but as separate examples. There is no projection of a patient, no reconstruction, no DICOM, no volume viewer and no 511 keV physics. These do not need inventing: permissively licensed GPU libraries cover the core of CT, SPECT and PET projection and reconstruction. The key design rule is to keep two geometries for every view. The *true* one comes from the mechanics and makes the raw data; the *reported* one comes from the controller and is used to reconstruct. Controller faults then create their own image errors. Model the Mediso AnyScan, a cleared SPECT/CT/PET machine with unusually complete public numbers. **Build first: the data contract between machine and image, then one SPECT slice from firmware to image**, then the table, CT, fusion and PET. The controller code will be your own: no clinical scanner firmware, bus map or timing chart was found in public. The scanner will run slower than real time, and images will be computed from a recorded machine log, not live.

*State: 31 December 2026. No simulation was run and nothing was benchmarked. How to read the claims:*

| Mark | Meaning |
|---|---|
| link, no mark | Read in the linked source |
| **[extract]** | Seen only in a search-result extract. Open the source before relying on it |
| **[calc]** | Own arithmetic from the stated inputs |
| **[est]** | Engineering estimate or textbook value, no source opened |
| **[design]** | Proposal of this report |
| **[local]** | Read in this repository or checked on this computer |

## The AnyScan gives one machine with public targets

The [FDA 510(k) summary K253844](https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253844.pdf) (letter of 29 December 2025) covers a family whose SPECT, CT and PET parts "maintain independent functionality". Older [Mediso brochure](https://storage.mtender.gov.md/get/f90f3bce-b59c-496c-80a8-af8bea87650d-1648789318922) data add the layout: table, SPECT, CT, PET in line, with one shared table on a CAN interface. The scans run one after another, which suits emulation: one table error reaches all three images. No clinical scanner doing PET and SPECT at the same time was found.

| Part | Public value to build against | Source |
|---|---|---|
| CT | 16 slices, 24 x 896 elements, 70 cm bore, 0.5 s fastest turn, 80-140 kV, 10-440 mA, 60 kW, 7.5 MHU | [510(k)](https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253844.pdf) |
| SPECT | 2 or 3 NaI heads, crystal 593 x 470 x 9.5 mm; low-energy (LEHR) collimator 7.4 mm and 170 cpm/uCi at 10 cm | [brochure](https://storage.mtender.gov.md/get/f90f3bce-b59c-496c-80a8-af8bea87650d-1648789318922) |
| PET | 24 LYSO detectors, 24,624 crystals of 3.9 x 3.9 x 20 mm, ring 84.8 cm, 15.2 cm axial, 5 ns window | [brochure](https://storage.mtender.gov.md/get/f90f3bce-b59c-496c-80a8-af8bea87650d-1648789318922) |
| PET limits | resolution < 5.2 mm at 1 cm, 5.0 cps/kBq, scatter fraction <= 44 %, PET/CT registration <= 4 mm | [510(k)](https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253844.pdf) |
| Table | 388.5 cm travel, height 46-83 cm, 229 kg patient, carbon fibre in two sections | [brochure](https://storage.mtender.gov.md/get/f90f3bce-b59c-496c-80a8-af8bea87650d-1648789318922) |

Motor data, brakes, axis speeds, the CAN protocol and PET timing resolution are not public. Fill these gaps from three substitutes and label them as substitutes:

- **[Mediso-folder DH-V service manual](https://nucleus.iaea.org/sites/nuclear-instrumentation/Shared%20Documents/Mediso%20GC%20manual/DH-V%20Service%20Manual%201.02.pdf)** (2006, two heads). It gives axis ranges, speeds, operating modes, homing order and the list of CAN drives. It is the best public pattern for the firmware.
- **[GE NM/CT 870 data sheet](https://stormoff.ru/pdf/GE_Discovery_NM_CT%20870.pdf)** for gantry speeds, table speeds and collision pads.
- **CT patents** for rotor mass, view trigger and generator behaviour. A patent shows what was disclosed, not what was shipped.

Two public sensitivity figures look contradictory but are not: 170 cpm/uCi belongs to the LEHR collimator, while the 220 cpm/uCi in the 510(k) belongs to LEHR-HS.

## True and reported geometry must never mix

This is the architecture to fix before writing any physics **[design]**:

```
 console / scan protocol
        |
 emulated controllers  <--- encoders, switches ---  mechanics (MuJoCo), drives,
 (Renode, FPGA model)  ---- torque, brake, kV --->  generator, heat, table sag
        |                                                   |
   REPORTED state                                       TRUE state
        |                                                   |
        +-----------------> machine log <-------------------+
                                 |
     phantom ---> projector (TRUE) ---> noise, detector, faults
                                 |
                      raw data files (blocks)
                                 |
     correction tables ---> reconstruction (REPORTED) ---> images, DICOM, viewer
```

**The machine log is the central interface.** One record per CT view, SPECT time slice or PET time block should hold: time, true and encoder angle, true and encoder table position (z, height), head radius, focal-spot position, kV, mA, exposure time, collimator and filter state, detector health, live time, gate and status bits. Correction tables (gain, centre of rotation, air scan, table offsets) must come from simulated service scans. If the true values are copied into them, miscalibration can never show.

**Three time scales, coupled loosely.** Renode's external control uses a default [100 us quantum](https://renode.readthedocs.io/en/latest/api-description/external-control.html), which the SPECT contour example already uses **[local]**.

| Layer | Step | Coupling **[design]** |
|---|---|---|
| Firmware, CAN, slow safety logic | 100 us | lockstep with the plant |
| Current loops, encoder edges, view-trigger divider, X-ray enable chain | 0.1-20 us | kept inside one drive, FPGA or machine model; never crosses the 100 us boundary |
| Mechanics, averaged kV, heat | 0.1-1 ms, heat slower | plant models |
| Photons and events | one CT view (about 0.5 ms), or 1-10 ms blocks | computed in batches from the log |

The view trigger shows why. A published CT design has [106,496 encoder positions and 984 views per turn](https://patents.google.com/patent/US6574301B1/en). At 0.5 s per turn that is an edge every 4.7 us and a view every 508 us. Rounding a trigger to 100 us moves the beam 0.072 degrees, or 0.25 mm at 200 mm radius **[calc]**: about a fifth of a view. So the trigger hardware must compute exact times and pass time stamps.

**Bulk data must bypass the signal bus.** Today every signal is forced to a float once per step ([orchestrator.py](../embeddyn/mechatronics/orchestrator.py)), and every event is a JSON line in a file that is reopened each time ([telemetry.py](../embeddyn/mechatronics/storage/telemetry.py)) **[local]**. An AnyScan-size CT needs about 42 MB per turn, or 85 MB/s at 0.5 s **[calc: 24 x 896 x 984 views x 2 bytes; view count borrowed from the patent]**. PET singles need 80-160 MB/s **[est: 10-20 Mcps x 8 bytes]**. Follow the camera precedent ([cameras.py](../embeddyn/mechatronics/cameras.py)): an [`Engine`](../embeddyn/mechatronics/adapters/engine.py) in its own process writes binary blocks and returns only scalars (count rate, dead time, dose rate), plus one event per block with path, offset, shape and hash. The orchestrator needs no rewrite.

**Feed detector firmware at the "digital hit" level** **[design]**: channel, time and charge, as a readout chip would send them. Full analogue pulses are affordable only for one detector block. Two versions of each FPGA function are needed: real HDL for milliseconds of scanner time, and a fast model with the same registers for whole scans, checked against each other on the same events.

**Expect slow runs.** The CT load test ran its 882-node CAN side 111 times slower than real time and rings of 124 small controllers 257 times slower ([stress results](../examples/mechatronics/ct-scanner/stress-results.md)) **[local]**. The twin needs about 12-15 controllers, not hundreds, but its speed is unmeasured. Long SPECT and PET scans are quiet for the firmware, so simulate the start and end of each bed position fully and fast-forward the middle.

## Most mechatronic blocks exist; the imaging blocks do not

All entries in the "has" column are **[local]**. "Build" is **[design]**.

| Subsystem | embeddyn has | Adopt | Build |
|---|---|---|---|
| **CT source, generator** | Tube heat model and drive to the anode study ([source part](../examples/mechatronics/projects/ct-scanner/parts/ct_scanner_twin_source_model_part.py), [fieldlink.py](../embeddyn/mechatronics/gui/fieldlink.py)); protocol formulas | [SpekPy](https://pypi.org/project/spekpy/) spectra (MIT) | kV and mA states, filament, rotor, arc, exposure timer, collimator blades; generator firmware |
| **CT detector, DAS** | Offline pixel physics, 16-200 keV ([scintillator.rs](../externals/solidcraft/companion/cfd-solvers-rs/src/case/scintillator.rs)); detector-ring load test | [XCIST](https://github.com/xcist/main) detector chain (BSD-3) | Integrator control in HDL, gain/offset/lag/crosstalk per channel, raw view format |
| **SPECT heads, collimators** | Orbit and two radial heads with STM32 firmware and infrared contouring ([project](../examples/mechatronics/spect-body-contour.yaml), [firmware](../examples/mechatronics/firmware/body-contour-l476/main.c)) | [PyTomography](https://github.com/PyTomography/PyTomography) (MIT) | Collimator, NaI response, energy windows, position logic, head swivel, collimator exchange |
| **PET ring, coincidence** | LYSO as a material, only up to 200 keV | [parallelproj](https://github.com/KUL-recon-lab/libparallelproj) (Apache-2.0); [PETSIRD](https://github.com/ETSInitiative/PETSIRD) data format (Apache-2.0) | Singles, crystal lookup, coincidence sorter, delayed window, dead time, Lu-176 background |
| **CT gantry** | MuJoCo rotation and tilt with ideal drives ([gantry part](../examples/mechatronics/projects/ct-scanner/parts/ct_scanner_twin_gantry_part.py)); two-axis servo with FPGA ([servo_drive](../examples/mechatronics/fpga/servo_drive/README.md)) | - | Imbalance, bearing drag, speed loop, view-trigger PLL, slip-ring part |
| **Table lift** | Ideal lift axis; screws, gears, motors ([couplings.py](../embeddyn/mechatronics/couplings.py), [motors.py](../embeddyn/mechatronics/motors.py)) | - | Scissor or screw lift, **fail-safe brake**, safety nut, load-side sensor |
| **Table horizontal** | Ideal travel axis; belts and racks ([belts.py](../embeddyn/mechatronics/drives/belts.py)) | - | Drive, clutch, free-float, sag and vibration, shared travel through all three planes |
| **Controllers, buses** | C2000, STM32, MSPM0 and other platforms; CANopen with an axis node ([canopen.py](../embeddyn/mechatronics/comms/canopen.py), [boards.py](../embeddyn/mechatronics/comms/boards.py)) | - | Object dictionary, scan sequencer, modes, homing |
| **Safety chain** | Fault injection on signals ([faults.py](../embeddyn/mechatronics/faults.py)); touch-pad stop in the SPECT firmware | - | Independent safety node, hardwired X-ray enable, motion/collision interlocks |
| **Phantom** | Ellipsoid torso and arms, for infrared only | [TotalSegmentator CT set](https://zenodo.org/records/10047292) (CC BY 4.0); [NIST tissue table](https://physics.nist.gov/PhysRefData/XrayMassCoef/tab2.html) | Analytic test phantoms, activity maps, breathing |
| **Reconstruction, corrections** | Nothing | [TIGRE](https://github.com/CERN/TIGRE) (BSD-3), [LEAP](https://github.com/LLNL/LEAP) (MIT), PyTomography, [STIR](https://github.com/UCL/STIR/blob/master/LICENSE.txt) (mostly Apache-2.0) | Pipeline using reported geometry and simulated calibration |
| **Viewer, DICOM** | Plots, 3-D scene, camera pictures; no volume view | [NiiVue](https://github.com/niivue/niivue) (BSD-2), [pydicom](https://pypi.org/project/pydicom/) and [highdicom](https://pypi.org/project/highdicom/) (MIT) | Fused view, sinogram and true-minus-reported plots, CT/NM/PT objects |

### Key numbers and model choices

**CT source.** Four coupled states are enough: kV, filament temperature with mA, anode heat with rotation, and focal-spot position. Tube arcs are the most useful fault: the generator cuts power for [about 1 ms](https://patents.google.com/patent/US7114850B2/en), so roughly two views at 508 us are lost **[calc]**. Commercial kV ripple, cable capacitance and filament constants were not found, so they stay adjustable parameters. When kV varies per view, keep one fixed energy grid: XCIST computes detector efficiency only at the first view, and its spectrum step can change the grid.

**CT detector.** A real converter to imitate is the [TI DDC3256](https://www.ti.com/lit/gpn/ddc3256): 256 channels, 24 bits, 50 us fastest integration, controlled by a clock and a conversion line. SolidCraft's pixel study can supply crosstalk and gain tables offline. Its own notes exclude electronic noise and afterglow **[local]**, and measured lag values for the usual ceramic scintillator were not found.

**SPECT.** The standard parallel-hole formula reproduces the brochure's geometric sensitivities within 7 % **[calc]**, so an analytic collimator is good enough for Tc-99m. Only about one photon in 10,000 passes the collimator **[calc]**, which is why plain Monte Carlo is slow. Lu-177, I-123 and I-131 need Monte Carlo tables for scatter and septal penetration. SolidCraft cannot simulate the NaI crystal today because sodium is missing from its [cross sections](../externals/solidcraft/companion/cfd-solvers-rs/src/case/scintillator/attenuation.rs); tellurium, zinc, germanium and bismuth are missing too, which excludes CZT and BGO **[local]**.

**PET.** The natural Lu-176 in the crystals gives [267-289 counts/s per cm3](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC6251911/fullTextXML), about 2 million singles/s for this ring before the energy window **[calc]**. That is free test data for the coincidence firmware, with no patient. Clinical 511 keV physics must come from outside SolidCraft, whose fits stop at 200 keV.

**CT gantry.** A patent describes a [rotor of about 900 kg](https://patents.google.com/patent/US7346143B2/en) with radii 570 and 970 mm. That gives 570 kg m2 and 45 kJ at 0.5 s per turn; reaching speed in an assumed 15 s takes about 480 N m and 6 kW peak **[calc]**. An emergency stop therefore needs a braking path, not just torque removal.

**Table lift.** Holding is harder than lifting. For an assumed 330 kg on a base-driven scissor at 15 degrees, the screw sees 12 kN and would back-drive with about 8.7 N m **[calc]**. A ball screw does not lock itself, so the brake is a safety part. Free fall over 0.4 m takes 0.29 s **[calc]**, too short for software alone.

**Table horizontal.** The 510(k) lists 400 mm of scanning in 5.5 s, so the drive must hold about 73 mm/s **[calc]**. Position accuracy on comparable CT tables is [+-0.25 mm](https://www.documents.philips.com/assets/20250204/bf3fb67b61304c7ea02cb27a0146e22b.pdf). A patent models the tabletop as a [5 Hz mode with damping 0.025](https://patents.google.com/patent/US9161726B2/en); it needs about 5 s to settle **[calc]**, so step-and-shoot needs smooth profiles. Sag matters most for fusion: with 117.9 kg on the table, measured PET-to-CT error reached [4.7 mm](https://jnm.snmjournals.org/node/47804) on one scanner. Reported sag across tables is about [0.7-6.6 mm](https://katalog.lib.cas.cz/KNAV/EdsRecord/edsair,edsair.doi.dedup.....1b800cd4e946de4f88a421cae2471d81) **[extract]**.

**Buses.** Start with CANopen. A SYNC every 5 ms with eight messages loads a 500 kbit/s bus by about 40 % **[calc]**; a 1 ms loop would not fit, so servo loops stay in the drives. EtherCAT is [named in a CT patent](https://patents.google.com/patent/US9420980B2/en) but embeddyn only recognises its packet type **[local]**, and no clinical CT using it was confirmed. [CiA 412](https://www.can-cia.org/can-knowledge/cia-412-canopen-profiles-for-medical-devices) covers collimators and dose meters; its generator and table profiles were never published. [CiA 425](https://can-cia.org/can-knowledge/cia-425-series-canopen-application-profile-for-medical-diagnostic-add-on-modules) covers injectors.

**Suggested controllers [design].** C2000 plus Artix-7 for rotation and table, starting from `servo_drive`; STM32L476 for SPECT contouring; STM32H7 as motion supervisor; C2000 or STM32 for the generator; two small independent controllers for safety; FPGA models for DAS and coincidence. Emulate a few detector controllers and model the rest.

## Collect these items before fixing the models

| Knowledge | Where | Access |
|---|---|---|
| Gantry modes, homing, axis tables, sensors | [DH-V manual](https://nucleus.iaea.org/sites/nuclear-instrumentation/Shared%20Documents/Mediso%20GC%20manual/DH-V%20Service%20Manual%201.02.pdf) | Free; its schematics appendix was not found |
| Acceptance limits for all three modalities | [510(k) K253844](https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253844.pdf) | Free |
| Decay lines and half-lives | [LNHB tables](http://www.lnhb.fr/nuclides/Tc-99m_tables.pdf), per nuclide | Free |
| Photon cross sections to 511 keV and above; Na, P, Ca, Te, I, Bi | Geant4 data through GATE, or NIST | Free; not yet collected |
| Raw CT projections with geometry | [TCIA low-dose CT set](https://www.cancerimagingarchive.net/collection/ldct-and-projection-data/); phantom part 1.8 GB | Free, CC BY 4.0; head scans controlled. Already log-converted and corrected, not detector raw |
| Real SPECT projections | [PyTomography tutorial data](https://zenodo.org/records/15314460) | Free, CC BY 4.0 |
| Real PET/CT patients | [TCIA FDG-PET-CT-Lesions](https://www.cancerimagingarchive.net/collection/fdg-pet-ct-lesions/) | Defaced version 2 is CC BY 4.0; re-read the licence for the version you download |
| Artefact reference pictures | IAEA atlases for [gamma cameras](https://www-pub.iaea.org/MTCD/Publications/PDF/Pub1141_web.pdf) and [SPECT/CT](https://www-pub.iaea.org/MTCD/Publications/PDF/P1860_web.pdf) **[extract]** | Free PDFs; one refused automatic download |
| CT-to-attenuation conversion per kV | [Carney 2006](https://www.osti.gov/biblio/20775136) **[extract]** | Constants must be read in the paper |
| Organ uptake per tracer | Published dose and uptake studies | Not yet collected |
| Scintillator lag values | [Hsieh et al.](https://scilit.com/publications/33cc83ffd0afa8aaa7181975d0c17770) | Only the abstract was seen |
| CT safety: IEC 60601-2-44 edition 4 (2026; sources disagree on the exact date) | IEC store; [preview](https://assets.vde-verlag.de/iec-normen/preview-pdf/info_iec60601-2-44%7Bed4.0%7Den.pdf) | **Paid.** Revises emergency-stop rules for linear movement |
| General safety, software, performance: IEC 60601-1, IEC 62304, NEMA NU 1 and NU 2 | Standards bodies | **Paid** |
| CANopen CiA 412 and 425 | CAN in Automation | Overview pages read; how to obtain the full documents was not checked |
| US CT rules | [21 CFR 1020.33](https://www.law.cornell.edu/cfr/text/21/1020.33) | Free |
| Vendor motor data, bus maps, correction-table formats, brake torque, pallet stiffness | Vendor service documents or your own measurements | **Not public** |

The most valuable paid item is IEC 60601-2-44. One [patent](https://patents.google.com/patent/US10285655B2/en) says IEC 60601 required a moving tabletop to stop within 10 mm in older revisions and 25 mm in revision 3, within 0.5 s and with 135 kg. That is second-hand and predates the new edition.

## Seven stages, each ending in a test that can fail

The research notes suggested two different starts: SPECT motion, or a 2-D CT slice. SPECT should go first. It already has working firmware, has the best public gantry manual, and has data rates around 0.1-0.2 MB/s per head **[calc]**. The 2-D CT slice then opens the CT stage. Pass limits below without a link are **[design]**.

| Stage | Build | Accept when | Main risk |
|---|---|---|---|
| **0. Contract and pilot** | Restore the GPU; machine-log format; bulk-data blocks and hashes; dummy engine | Two runs with one seed give identical logs and blocks; no pixel data in telemetry; real-time factor measured with 4, 8 and 12 controllers at 100 us | Emulation too slow; one-client limit of the emulator's control server |
| **1. SPECT slice** | Existing contour firmware; add rotation drive, collimator projector, noise, reconstruction, simple slice view | Point source at 10 cm: 7.4 +-0.5 mm and 170 cpm/uCi +-10 %. An injected centre-of-rotation error of 0.5 pixel or more degrades the image; the firmware's calibration brings it within [+-1 mm](https://mgw3.aerb.gov.in/images/PDF/NuclearMedicine/SPECT-CT-SPECT-Gamma_Camera_QA_test_format.pdf) **[extract]** | True geometry leaking into the reconstruction, which hides every fault |
| **2. Table and safety** | Lift and horizontal drives with firmware, brakes, two position sensors, sag, stops, safety node | Horizontal +-0.25 mm, lift +-0.5 mm; 5 Hz response reproduced; brake loss detected from the load-side sensor; every guard has a failing test | Mechanical parameters are substitutes, so stopping distances are not real |
| **3. CT** | First a 2-D fan-beam slice; then axial; then 16-slice helical with view-trigger HDL, generator, enable chain | Water within [+-7 HU](https://accreditationsupport.acr.org/support/solutions/articles/11000056197-phantom-testing-ct-revised-11-9-2022-) **[extract]**; noise falls as 1/sqrt(mAs); a dead channel gives a ring at the calculated radius; resolution 15.9 lp/cm +-10 % at 2 % MTF; the TCIA phantom matches its supplied images | Multi-row helical reconstruction with a curved detector was not confirmed in one TIGRE or LEAP call |
| **4. SPECT/CT fusion** | CT-based attenuation correction, shared table offset, alignment calibration | Point source aligned below 1 mm without load; a sag fault moves it by the injected amount; uniform cylinder within [+-10 %](https://www.bag.admin.ch/dam/de/sd-web/xqx59QBsgo0N/Guideline_QA-of-cameras-in-nuclear-medicine.pdf) | Correct-looking images from two errors that cancel |
| **5. PET** | Singles, coincidence HDL plus fast model, randoms, scatter, normalisation; time-of-flight last | 510(k) limits: < 5.2 mm, 5.0 cps/kBq, scatter fraction <= 44 %, sphere contrasts; HDL and fast model agree on the same events | Event rate, and memory for time-of-flight data |
| **6. Whole machine** | Console, one patient through all planes, fused viewer, DICOM | One log yields three registered images; an independent viewer opens them; DICOM geometry equals the reported log; registration <= 4 mm with load | Integration work around the physics |

Monte Carlo is a check inside stages 1, 3 and 5, not a stage of its own. Use [GATE 10](https://github.com/OpenGATE/opengate) (LGPL-3.0) offline on recorded trajectories. It cannot run live: a full PET model reached [about 3,000 positrons/s](https://pmc.ncbi.nlm.nih.gov/articles/PMC7183520), roughly 100,000 times below a 370 MBq patient **[calc]**. For PET scatter, [MCGPU-PET](https://github.com/DIDSR/MCGPU-PET) is public domain, but its own pages disagree on speed by a factor of 100, so plan with the lower 1 million coincidences/s.

**"Realistic" must be measured, not judged by eye.** Compare noise texture, resolution, contrast and count statistics with real data. Use a different projector or finer grid to make the data than to reconstruct it; otherwise the result looks better than it should. Do not let a generative network make the final image: it can invent or hide the very artefacts under test.

## Faults that reach the image are the real product

An image simulator alone would add little to existing tools. No public project was found that joins controller firmware, mechanics and all three modalities to images, though the search was limited. The recalls below are published; the injection and the expected result are **[design]**.

| Published case | Inject | Firmware should | If it does not, the image shows |
|---|---|---|---|
| [Loose head bolts, GE Infinia, 2013](https://www.itnonline.com/article/patient-killed-during-nuclear-imaging-scan), one death, Class I | Mount stiffness falls with bolt preload | Flag a changing centre of rotation or head tilt; stop | Growing blur, then ring-shaped point sources. The final fall is a hazard case, not an image case |
| [Vertical brake defect, Philips MX8000](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=101478), downward motion with patient | Brake torque lost; motor encoder still plausible | Compare motor and load sensors; stop X-rays, re-enable the drive | Vertical shift between CT, SPECT and PET; wrong attenuation near the diaphragm |
| [Cradle sinks with large patients, GE Revolution CT](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=146710) | Load above holding torque | Detect drift at standstill | Slow blur and vertical offset during a long scan |
| [Ball screw misaligned after service, Philips Big Bore](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRes/res.cfm?id=215655) | Friction rise, then nut failure | Trend motor current; safety nut holds | Height ripple first, then scan abort |
| [Unintended radial motion, Siemens Symbia Intevo Excel](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=129665) | Radial runaway | Independent speed limit and pad stop | Resolution changes with angle |
| [Head can touch patient, Philips BrightView XCT](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRes/res.cfm?id=148704), faulty setup script | Wrong trajectory file | Check clearance against measured contour | Usually none: the scan can look good while the motion is unsafe |
| [Collimator change with patient on bed, Siemens Symbia S](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=80492) | Missing workflow interlock | Refuse the command | None: a pure safety test |

Add controller faults that no recall covers but that show clearly **[design]**:

| Fault | Expected image sign |
|---|---|
| Lost encoder counts or one slipped view | Double edges, streaks; one view is 1.3 mm at 200 mm radius **[calc]** |
| Table speed error | Wrong length, helical distortion, PET/CT shift |
| kV error | HU shift, then wrong attenuation, SPECT and PET activity |
| Tube arc not flagged | Streaks |
| CT channel drift | Ring |
| Phototube gain drift | Hot or cold spots, rings |
| Lost PET block or wrong timing table | Sinogram gaps; blur and more noise |
| Wrong clock between dose calibrator and scanner | Uniform activity error |

The common lesson from the lift cases is that motor-side feedback can look healthy while the load moves. That makes the load-side sensor and brake test the first safety functions to emulate. Each scenario needs a pair of runs, fault off and fault on, and the fault-off run must stay clean.

## Limits, licences and this computer

**What emulation cannot prove.** Renode runs a chosen instruction rate, not cycle-accurate timing, so worst-case timing, electromagnetic immunity, real stopping distance, structural strength and radiation safety need hardware. Image quality against a real scanner needs phantom measurements. FDA's [2023 modelling guidance](https://www.fda.gov/media/154985/download) names hardware-in-the-loop testing as an example of in-silico device testing, but no text was found on how emulator-only evidence is judged. Mark every image "simulated, not for diagnosis", in the pixels and in DICOM.

**Do not ship these inside the product without a licence decision:**

| Item | Reason | Use instead |
|---|---|---|
| [ASTRA](https://github.com/astra-toolbox/astra-toolbox), [GGEMS](https://github.com/GGEMS/ggems), [xpecgen](https://pypi.org/project/xpecgen/), CASToR **[extract]** | GPL-3.0 | TIGRE, LEAP, SpekPy, parallelproj |
| [SIRF as distributed](https://github.com/SyneRBI/SIRF/blob/master/LICENSE.txt); [GHDL](https://github.com/ghdl/ghdl) | GPL-2 | STIR directly; Verilog |
| Orthanc server (GPL **[extract]**) and [worklist plugin](https://orthanc.uclouvain.be/book/plugins/worklists-plugin-new.html) (AGPL) | Copyleft | Separate, user-installed service |
| [SIMIND](https://www.msf.lu.se/en/research/simind-monte-carlo-program/downloads) | Research and teaching only, no named licence | GATE 10 as a separate program |
| [XCAT](https://cvit.duke.edu/resource/xcat-phantom-program/), [ICRP 145](https://www.icrp.org/publication.asp?id=ICRP%20Publication%20145) | No public redistribution right found | Own analytic phantoms and TotalSegmentator CT; let users add their own files |
| XCIST voxel phantoms; TotalSegmentator [extra tasks](https://github.com/wasserth/TotalSegmentator) | Some phantoms may derive from XCAT **[extract]**; extra tasks are free only for non-commercial use | The open `total` task |

**This computer [local].**

- **GPU currently unusable.** `nvidia-smi` fails because the loaded kernel module is 580.196.07 while the installed library is 580.196.11. A restart is pending and should fix it (inferred, not tried).
- **The V100 has 32 GB, not the 16 GB that the research notes assumed.** A full time-of-flight PET sinogram of about 17 GB **[calc]** would fit once, but not with working copies. System memory, 31 GB, is now the tighter limit. List-mode reconstruction and CT in blocks remain the right choice.
- **Both GPUs are leaving mainstream support.** PyTorch 2.14 is the [last release with ready-made packages](https://dev-discuss.pytorch.org/t/notice-cuda-12-6-wheels-will-no-longer-be-published-from-pytorch-2-15-drops-maxwell-pascal-volta/3432) for the V100 and for the GTX 1050 Ti's generation; later versions must be built from source with CUDA 12.6. Pin CUDA 12.x and PyTorch 2.14, and keep a CPU path for small demos.
- **Speed is promising.** PyTomography reports a clinical SPECT reconstruction in [10.6 s on a V100](https://arxiv.org/html/2309.01977v6). No helical CT time on this card was found.

**Pin the data formats too.** PETSIRD changes incompatibly between versions: its newest release is [0.13.3](https://github.com/ETSInitiative/PETSIRD/releases), while [STIR 6.5](https://github.com/UCL/STIR/releases) reads 0.12 with limits. No SPECT equivalent was found, so mirror its time blocks for motion and dead time.

**Open questions, in order of effect on the plan:**

1. How fast do 12 controllers and one FPGA model run together at 100 us?
2. Can TIGRE or LEAP reconstruct a 16-row curved-detector helical scan correctly?
3. Can you obtain service data for one real SPECT gantry and table? Without it, motion is plausible but not machine-specific.
4. Must PET performance match only the AnyScan limits, or also modern silicon-sensor scanners with [about 210 ps](https://jnm.snmjournals.org/content/60/7/1031) timing?

## Conclusion

The hard part is not any single physics model but the discipline of separating what the machine did from what it believes it did. If that holds, the images become a test instrument for firmware: a 2 mm brake slip, a missed encoder pulse or a stale calibration table becomes something an engineer can see and measure. If it fails, the twin will produce attractive pictures that prove nothing.

That also sets the first decision. Do not start with a better patient or a Monte Carlo engine. Start with the machine log and one point source seen by one SPECT head whose real firmware can get its position wrong. When that error appears in the image, and disappears after the firmware's own calibration, the architecture is proven; CT and PET then extend it.
