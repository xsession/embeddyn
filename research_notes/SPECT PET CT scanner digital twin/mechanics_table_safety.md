# Mechanics, actuators, sensors and motion safety of a SPECT/PET/CT scanner

Compiled 2026-12-31. Value labels: **[S]** = stated in a cited source; **[C]** = calculated here from sourced values; **[E]** = engineering estimate or general knowledge without a source, to be tuned.
Source-quality notes: many mechanism details come from patents (what was claimed, not proof of what was shipped). Items marked "(search extract)" were read only as a search-result extract, not as the full page. The full text of IEC 60601-2-44, -2-28, -2-54, -1-3, 61217, 61675 and 62304 was not read (paywalled).

## 1. CT gantry

### Takeaway
Model the rotor as a ~900 kg ring (J ~570 kg·m²), 0.25-1.5 s/rev, with a large bearing, belt or direct drive, slip ring, about 10^5 encoder counts/rev and a phase-locked view trigger. Residual imbalance, drive ripple and encoder jitter are the disturbances that matter to the image.

### Cited Findings
**Mass, inertia, speed, g-load**
- Rotor without adjustable weights ~900 kg; modelled as a hollow cylinder, inner radius 570 mm, outer 970 mm; J = ½·m·(r1² + r2²). 100-400 kg of weights moved ±15 mm radially change the rotation time from 0.42 s to 0.382 / 0.468 s (J1·T2 = J2·T1). [S] — [US7346143B2](https://patents.google.com/patent/US7346143B2/en)
- A second patent gives 800-900 kg for a populated single-source drum at up to 240 rpm (0.25 s/rev). [S] (search extract, from the result set containing [US9080606](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/9080606); exact patent attribution not confirmed)
- X-ray tube at 0.7 m radius, 0.275 s/rev: ~37 g. [S] (search extract, result set containing [US7593502](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/7593502); attribution not confirmed). Check: ω²r gives 37.2 g. [C]
- Product values: mid-range CT 0.35 (option), 0.4, 0.5, 0.75, 1.0, 1.5 s/rev; 720 mm aperture; focus-isocentre 570 mm; focus-detector 1040 mm; tilt -24° to +30° in 0.5° steps; gantry 2036 kg; standard table 360 kg, bariatric table 650 kg. [S] — [Philips CT 5300 specification](https://www.documents.philips.com/assets/20250204/bf3fb67b61304c7ea02cb27a0146e22b.pdf)
- High end: 0.25 s/rev, scan speed 737 mm/s (Turbo Flash), table load 307 kg, 78 cm opening. [S] — [SOMATOM Force](https://www.siemens-healthineers.com/en-us/computed-tomography/dual-source-ct/somatom-force) (search extract)
- SPECT/CT: 0.33 s minimum CT rotation, 70 cm bore, 106.4 cm tunnel length. [S] — [Symbia Pro.specta](https://siemens-healthineers.com/it/molecular-imaging/spect-ct-scanner/symbia-prospecta) (search extract)

**Bearings**
- Four-wire-race ball bearing: ~10 ft·lb (13.6 N·m) turning torque against ~50 ft·lb (68 N·m) for older designs, for a 6 ft, 1500 lb (680 kg) disk. [S] — [US6188743B1](https://patents.google.com/patent/US6188743B1/en)
- Radial air bearings gave 0.27 s/rev on a 256-slice scanner. [S] — [ITN, 2007](https://www.itnonline.com/content/philips%E2%80%99-new-256-slice-ct-scans-heart-two-beats), [Design World](https://www.designworldonline.com/radial-air-bearings-help-ct-scanners-see-into-your-heart/) (search extracts). Design World also claims "up to 400 rpm (0.15 s)": a design-capability claim that conflicts with the product figure; do not use it as an operating speed.

**Drive**
- Belt: a 1.5 hp motor turned the 680 kg disk at 90 rpm through a 5-groove poly-V belt, with angular rate accuracy "better than 0.1%"; toothed belts modulate gantry speed at the tooth frequency. [S] — [US6188743B1](https://patents.google.com/patent/US6188743B1/en)
- Direct drive: magnets on the rotating part, winding on the stationary part, resolver for position and speed; stated benefit is less noise. [S] — [US6553091](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/6553091) (search extract)

**Encoder and trigger**
- 106,496 encoder positions/rev; 984 views/rev (0.3659°/view); non-integer ratio 108.23. A 300-tooth encoder pinion turning 13× gantry speed gives noise at ~13 Hz and ~300 Hz at 1 rev/s. Raw encoder frequency varies ±10%; plain PLL ±5% (too loose for many applications); 64-view moving-average filter with lag accumulator ±1%. In cine, the first trigger of each rotation must stay within 10% of a view of the first rotation's trigger. [S] — [US6574301B1](https://patents.google.com/patent/US6574301B1/en)

**Balancing**
- Static imbalance = centre of mass off axis; dynamic imbalance = tilted principal axis causing a bending moment. Piezo sensors in three stator feet separate the two. Weights move by spindle drives. [S] — [US7346143B2](https://patents.google.com/patent/US7346143B2/en)
- Automatic balancer: two weight units at maximum radius, each on two perpendicular lead-screw axes with servo motors; accelerometers or strain gauges on gantry/bearing plus motor-torque signal. Slow rotation for static, normal speed for dynamic. The screw pitch holds the weights unpowered. No tolerance value given. [S] — [US6748806B2](https://patents.google.com/patent/US6748806B2/en)
- Image-based method: compare projection positions of a steel ball at low and high speed; the Fourier component gives imbalance size and phase. Imbalance L = m·r. [S] — [US10702221B2](https://patents.google.com/patent/US10702221B2/en)

**Slip ring**
- 120-280 rpm; power rings ~1 m diameter with fibre brushes, several kW; bore up to 1270 mm; non-contact data (optical or capacitive) 1 to 20+ Gbit/s; separate bidirectional control channel. [S, vendor marketing] — [Moog](https://www.moog.com/news/blog/Industrial/key-slip-ring-technology-behind-medical-ct-systems.html)
- One catalogue product: up to 5 Gbit/s capacitive, 300 rpm maximum. [S] — [Moog GAT ROTOCT](https://directindustry.com/prod/moog-gat-gmbh/product-5831-1898130.html) (search extract)
- Contactless alternative: rotary transformer, ~300 V and 500 A for a 150 kW system. [S] — [US7717619](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/7717619) (search extract, attribution from result set)

### Inferences
- [C] For 900 kg, 0.57/0.97 m: J = 570 kg·m².

| s/rev | ω rad/s | g at 0.7 m | Kinetic energy | Force per 1 mm centre-of-mass offset | Torque, peak power for 15 s spin-up [E: 15 s] |
|---|---|---|---|---|---|
| 0.50 | 12.6 | 11.3 | 45 kJ | 142 N | 477 N·m, 6 kW |
| 0.35 | 18.0 | 23.0 | 92 kJ | 290 N | 682 N·m, 12 kW |
| 0.275 | 22.8 | 37.2 | 149 kJ | 470 N | 868 N·m, 20 kW |
| 0.25 | 25.1 | 45.1 | 180 kJ | 568 N | 954 N·m, 24 kW |

- Motor sizing is set by acceleration, not friction (10-70 N·m). A tripped drive leaves 45-180 kJ in the rotor, so emergency stop needs a braking resistor or controlled deceleration; removing torque alone means a long coast.
- [C] 106,496 counts/rev = 12.2 arcsec, ~29 µm of arc at 0.5 m radius.
- Rotor equation: J·dω/dt = T_motor − T_bearing(ω) − T_windage(∝ω²) − m·g·e·cos(θ+φ) + T_ripple(k·θ). Static imbalance gives a once-per-rev torque and a rotating force m·e·ω²; dynamic imbalance gives a moment (I_xz, I_yz)·ω².
- Tilt adds a gravity component along the bearing axis and a holding load on the tilt actuator.

### Gaps
- No source found for magnetic bearings in production CT gantries; no value for bearing stiffness, air gap or air pressure; no manufacturer's imbalance limit.
- No published manufacturer speed-stability tolerance. Usable anchors: 0.1% rate accuracy (patent experiment) and ±1% trigger frequency.
- Full slip-ring power (kW) for a named scanner not found.

## 2. SPECT gantry

### Takeaway
SPECT motion is slow (up to 3 rpm, ~10 mm/s) but moves 300 kg-class heads directly over the patient. The model is dominated by gravity load, holding brakes, structural sag against angle, and collision sensing.

### Cited Findings
**Reference data set: GE NM/CT 870 CZT** (all [S], [data sheet](https://stormoff.ru/pdf/GE_Discovery_NM_CT%20870.pdf), hosted by a distributor). CZT heads are slimmer and lighter than NaI heads.

| Item | Value |
|---|---|
| Gantry mass | 3546 kg without collimators |
| Size, bore | 220 cm deep × 218 cm wide × 211 cm high, 70 cm bore |
| Rotation | 0.033-3.0 rpm automatic; 1.0 or 3.0 rpm manual; range 540° |
| Independent radial speed | 50 or 75 cm/min (8.3 or 12.5 mm/s) |
| Lateral (tangential) speed | 50 or 75 cm/min |
| Scan radius (LEHR) | 10 to 35 cm |
| Head swivel | 0-180° about detector axis; caudal/cephalic ±45° |
| Head geometry | 90° and 180° opposing |
| Emergency stops | 5; stop all system motion |
| Collision sensing | Pressure pads on collimator faces and on the contouring device; automatically halt detector and table |
| Body contouring | Real-time infrared |
| Collimator | WEHR 50 kg each; dual cart stores and swaps both in one session |
| Installation | Gantry fixed to the floor, not on rails, for centre-of-rotation stability |

- The Optima NM/CT 640 data sheet lists the same rotation and radial speeds. (search extract, [Scribd copy](https://www.scribd.com/document/438373557/datasheet-optima-640))

**Head mass**
- Philips Forte head: 660 lb (~300 kg), including lead collimators. [S] — [ITN 2019](https://www.itnonline.com/article/philips-forte-gamma-camera-recalled-possibility-crushing-patient)
- "Around 1,300 pounds or more" (~590 kg) for nuclear cameras. [S, trade press, unclear if per head] — [ITN 2013](https://www.itnonline.com/article/patient-killed-during-nuclear-imaging-scan)
- Low-energy collimators can be ~80 lb (36 kg) lighter than medium-energy ones, which shifts the head's centre of gravity. [S] (search extract, detector-mount patent results incl. [US4692625](https://patents.justia.com/patent/4692625))

**Mechanisms**
- Radial: motor turns an acme screw through a carriage on two guide rods, one motor and screw per head; ball screw or rack and pinion are alternatives. Leaf chains, not counterweights, prevent canting. Rotation: electric motor gears to a large bearing race. Table: motor and threaded screw in each pedestal. [S] — [US5097132A](https://patents.google.com/patent/US5097132A/en)
- Older ring gantry: ¼ hp permanent-magnet DC gearmotor rotates a 132 cm annulus of a 3000-4000 lb camera; ⅛ hp DC motor for the stretcher; counterweights opposite the head; adjustable pins put the head's centre of gravity on its pivot for each collimator; a brake locks head angle. [S] — [US6255656B1](https://patents.google.com/patent/US6255656B1/en)
- Multi-column CZT ring: counterweight at least 2× the moving mass on a cable; torque limiter releases at ~0.2 kgf toward the patient and ~0.8 kgf away; without it a 12 kg-capable motor plus a 10 kg section could press with 22 kgf. A spring-loaded brake grips the column if the cable breaks. Compensation can be omitted for columns within 45° of horizontal. [S] — [US9295439B2](https://patents.google.com/patent/US9295439B2/en)
- Contour sensor: 2 mW infrared laser, 1 mm beam, ~90° sweep, 75-200 points per profile, each averaged ~10 times, 1 cm slices, millimetre-order resolution. [S] — [US5376796A](https://patents.google.com/patent/US5376796A/en)

**Centre of rotation (COR)**
- ±1 mm on mean COR offset in one regulator's test form. [S] — [AERB QA format](https://mgw3.aerb.gov.in/images/PDF/NuclearMedicine/SPECT-CT-SPECT-Gamma_Camera_QA_test_format.pdf) (search extract)
- On a 128×128 matrix: mean x-offset under ±0.4 pixel, x-error range under 1.0 pixel. [S] — [King's College London](https://ehealth.kcl.ac.uk/tel/Nuclear-Medicine/quality-control_v1/04-08_gamma-cameras.html) (search extract)
- Reject collimators whose COR differs over 0.5 pixel from the mean (author proposal). [S] — [OSTI 7074444](https://www.osti.gov/biblio/7074444) (search extract)
- COR error comes from mechanical effects and collimator/axis misalignment, can differ per collimator and radius, and turns point sources into rings. [S] — [Dutch guideline](https://richtlijnendatabase.nl/gerelateerde_documenten/f/17299/SPECT%20Gamma%20Camera.pdf) (search extract)
- Head tilt makes one projection line cross several transaxial planes. [S] — [J Nucl Med](https://jnm.snmjournals.org/content/28/10/1592.full.pdf) (search extract)

### Inferences
- [C] Radial lift of a 300 kg head at 12.5 mm/s needs only ~37 W plus losses. Holding is the hard part: 2.9 kN static.
- [C] Unequal radii: 300 kg × 0.1 m = ~294 N·m gravity torque on the rotation drive, varying as cos θ.
- Error model to inject into the projector: head offset at angle θ = COR0 + a·cos θ + b·sin θ (gravity sag) + c(collimator mass, radius), plus tilt angle and backlash sign change when gravity torque reverses. Tune amplitude so a healthy machine stays inside ±1 mm.
- Contouring loop: laser or IR profile → minimum-distance trajectory r(θ) with margin → radial servo. The pressure pad stays as an independent hardware stop.

### Gaps
- No published stopping distance or trip force for collision pads; no AAPM 177 or NEMA NU 1 numeric tolerance read; no collimator exchange time in seconds.

## 3. Patient table

### Takeaway
Use 227 kg rating (SPECT/CT) or up to 307 kg (CT), ±0.25 mm longitudinal and ±0.5 mm vertical accuracy, 100-200 mm/s normal speed. Pallet sag of several mm (0.7-6.6 mm measured, up to 20 mm reported) is the main cause of mechanical misregistration, and it differs between the CT, PET and SPECT planes.

### Cited Findings
**Product values** (all [S])

| Item | GE NM/CT 870 CZT | Hitachi Scenaria View CT | Philips CT 5300 |
|---|---|---|---|
| Load | 227 kg | 250 kg (220 kg extended) | 235 / 307 kg |
| Table mass | 565 kg | 500 kg | 360 / 650 kg |
| Height | 59-100 cm | 49-97 cm | lowest 53 / 43 cm |
| Vertical speed | full range in 26 s (fast), 34 s (slow) | up 35, down 40, slow 20 mm/s | - |
| Horizontal | 24.8 / 100 mm/s manual; whole-body 5-30 cm/min, option 200 cm/min | 5-200 mm/s scan, 2110 mm travel | 1-300 mm/s |
| Accuracy | - | ±0.25 mm in/out, ±0.5 mm up/down | ±0.25 mm z |
| Top | carbon fibre, 40 cm wide, <10% loss at 140 keV | carbon fibre, 47.5 cm wide | - |
| Release | cradle release at rear | free-float switches both sides | - |

Sources: [GE](https://stormoff.ru/pdf/GE_Discovery_NM_CT%20870.pdf), [Scenaria tender document](https://storage.mtender.gov.md/get/cb1ae66d-8f23-47eb-900d-7f2d947863b2-1725531644804) (from a public tender), [Philips](https://www.documents.philips.com/assets/20250204/bf3fb67b61304c7ea02cb27a0146e22b.pdf).

**Lift kinematics**
- Scissor: motor → coupling → ball screw at the lower end of one leg; zero-clearance adjustment removes play; limit switch cuts the motor. [S] — [US4984774A](https://patents.google.com/patent/US4984774A/en)
- Swing-arm (parallelogram-like): two boomerang arm pairs, hydraulic cylinder or ball screw; raising also moves the table toward the gantry; lowest height under ~24 in; rotary potentiometer by belt; hand-turned threaded-rod jack for power loss. [S] — [US6637056B1](https://patents.google.com/patent/US6637056B1/en)
- Telescopic two-stage: worm gearbox (non-reversible), three-gear train, one stationary and one rotary ball screw; slotted gears with safety blocks lock the train if a gear detaches. [S] — [US7631749B2](https://patents.google.com/patent/US7631749B2/en)

**Horizontal drive**
- Motor → reducer → clutch → toothed belt with clamp on the carriage, or lead screw; magnetic absolute linear sensor on the rail. [S] — [US6955464B1](https://patents.google.com/patent/US6955464B1/en)
- Metal band drive with electromagnetic clutch; gripping a tape switch opens the clutch for hand movement; the encoder is on the band, so position is kept while declutched. [S] — [US4984774A](https://patents.google.com/patent/US4984774A/en)
- Rack and pinion, worm gearbox, clutch, fail-safe electromagnetic brake, brushless DC motor, motor incremental or load absolute encoder. [S] — [US7103931B2](https://patents.google.com/patent/US7103931B2/en)

**Deflection and misregistration**
- Tip deflection, total load W uniformly spread: cantilever WL³/8EI; simply supported 5WL³/384EI; fixed both ends WL³/384EI (48× better than cantilever). [S] — [US5097132A](https://patents.google.com/patent/US5097132A/en)
- CT table sag across tables: ~0.7 to 6.6 mm. [S] — [table sag study](https://katalog.lib.cas.cz/KNAV/EdsRecord/edsair,edsair.doi.dedup.....1b800cd4e946de4f88a421cae2471d81) (search extract)
- Patents report up to 6 mm at clinical sites and up to 20 mm as the bed extends. [S] (search extracts, result set with [US6895105](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/6895105) and [US6885165](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/6885165))
- Best measured loaded/unloaded data, PET-to-CT error with 117.9 kg on the table (mean ± SD, max): scanner 1: 2.7±0.6 (3.3) → 3.1±0.9 (4.7) mm; scanner 2: 2.1±0.3 (2.6) → 2.5±0.3 (3.0) mm; scanner 3: 0.9±0.3 (1.2) → 2.9±0.6 (3.7) mm. [S, conference abstract] — [JNM 2020](https://jnm.snmjournals.org/node/47804)
- Compensation: sense sag by fibre Bragg grating, laser or string encoder, then apply rigid transform T to image or system matrix; continuous bed motion needs correction before reconstruction. [S] — [US8511894B2](https://patents.google.com/patent/US8511894B2/en). Or tilt/raise the table with front and rear servo elevators. [S] — [US8191190B2](https://patents.google.com/patent/US8191190B2/en)
- Support designs: telescopic support under the top in both the NM and CT positions [S] — [GE](https://stormoff.ru/pdf/GE_Discovery_NM_CT%20870.pdf); rear-bed support [S] — [Symbia Intevo Bold](https://www.siemens-healthineers.com/it/molecular-imaging/xspect/symbia-intevo-bold) (search extract).

**Vibration ("diving board")**
- Tabletop mode 5 Hz, damping ratio 0.025: G(s) = 986/(s² + 1.57s + 986). [S] — [US9161726B2](https://patents.google.com/patent/US9161726B2/en)
- Smooth step: s(t) = A[t/T − sin(2πt/T)/2π], e.g. A = 50 mm, T = 1 s; about 46-47% less vibration than an S-curve at 300 and 450 lb. Two-impulse shaper: K = exp(−ζπ/√(1−ζ²)), C1 = 1/(1+K), C2 = K/(1+K), delay π/ωn. Human shuttle test: peak 282 mm/s, 886 mm/s². [S] — [same](https://patents.google.com/patent/US9161726B2/en)
- Passive option: friction-damped roller under the cradle. [S] — [US9512896B2](https://patents.google.com/patent/US9512896B2/en)

**Emergency stop**
- A patent states that IEC 60601 "rev 1 and 2" require a moving tabletop to stop within 10 mm, and "rev 3" within 25 mm, both within 0.5 s of power removal with 135 kg, then free float. [S, secondary; verify in the standard] — [US10285655B2](https://patents.google.com/patent/US10285655B2/en)
- Dynamic braking: M·x'' = −(Ke·Kf/R)·x'; stopping distance = M·R·v0/(Ke·Kf); peak deceleration = Ke·Kf·v0/(M·R). A capacitor holds the brake circuit until stopped, then releases to free float. Example motor: three-phase PM AC servo. [S] — [same](https://patents.google.com/patent/US10285655B2/en)

### Inferences
- [C] For a uniformly loaded cantilever, tip sag and first mode are linked: δ = g·3.516²/(8ω²). 5 Hz ↔ 15 mm; 8 Hz ↔ 6 mm; 10 Hz ↔ 3.8 mm; 20 mm ↔ 4.4 Hz. The patents' 5 Hz and up-to-20 mm agree, so one EI value can serve sag and vibration.
- Misregistration = δ(L_PET or L_SPECT) − δ(L_CT), growing as L³ to L⁴; also a pitch angle (slope) and a few-mm change per bed position. Whole-table (carriage) motion makes sag constant; pallet extension does not.
- [C] Required mean deceleration v²/2d: 100 mm/s: 0.5 m/s² (10 mm), 0.2 (25 mm); 200 mm/s: 2.0 / 0.8; 300 mm/s: 4.5 / 1.8; 737 mm/s: 27 / 10.9 m/s². Fast helical modes therefore cannot plausibly meet the simple limit; the 2026 edition of IEC 60601-2-44 revised this area (section 6).
- [C] Settling at 5 Hz, ζ = 0.025: 4/(ζω) = 5.1 s, so step-and-shoot needs shaping or smooth profiles.
- Scissor lift, screw at the base, single stage: F = W·cot θ (n stages: n·W·cot θ). Torque = F·p/(2πη). [C, with assumed 330 kg lifted, 5 mm lead, η = 0.9]: θ = 15°: 12.1 kN, 10.7 N·m; 30°: 5.6 kN, 5.0 N·m; 45°: 3.2 kN, 2.9 N·m. Back-driving torque at 15° is ~8.7 N·m, so a ball screw needs a brake. Lift power at 40 mm/s: ~130 W before losses.
- [C] Free fall over 0.4 m takes 0.29 s and ends at 2.8 m/s: too fast for software alone, so mechanical protection is needed.

### Gaps
- No linear-motor table confirmed; no EI, layup or sag curve for a named pallet; no brake torque or motor power for a named table.

## 4. Motors, drives, brakes and sensors

### Takeaway
Typical arrangement: PM synchronous/brushless servos, worm or ball-screw transmission, spring-applied brake, motor encoder plus load-side absolute sensor, clutch for hand release, and pressure pads or tape switches. Compare the two position sensors continuously.

### Cited Findings
- Brake-failure monitor: sample position at drive stop (P1), after brake engages (P2), T seconds later (P3) and before the next move (P4); check P1→P2, P2→P3, P3→P4, and any drift while stationary; also monitor brake electrical values. Responses: re-enable the drive, retract the pallet, move the load to a balanced position, then cut power. No numeric thresholds. [S] — [US8136184B2](https://patents.google.com/patent/US8136184B2/en)
- Fail-safe brake with motor incremental and load absolute encoders prevents tilt collapse after gear, motor or motor-brake failure. [S] — [US6986179](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/6986179) (search extract)
- Brakes at two stages protect against a single failure. [S] — [US7607183](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/7607183) (search extract)
- Industrial drive reference: Safe Torque Off, SS1 (ramp then STO), safely limited speed, safe brake control and brake test, offered at SIL 2/PL d to SIL 3/PL e. [S] — [Beckhoff TwinSAFE](https://www.beckhoff.com/en-ph/products/motion/twinsafe-safe-drive-technology/) (search extract); example SIL 2, PL d, PFHd 30×10⁻⁹/h, 20-year life [S] — [SEW](https://download.sew-eurodrive.com/download/html/33351589/en-EN/37574424203.html) (search extract)

### Inferences
Suggested axis table for the emulator (ranges [E] unless sourced above):

| Axis | Motor, transmission | Sensors | Hold on power loss |
|---|---|---|---|
| CT rotation | 5-25 kW servo with poly-V belt, or ring torque motor | ~100k count encoder, index, motor sensor | coast or brake; no gravity load if balanced |
| Gantry tilt | servo, ball screw or actuator | absolute angle, limits | brake or self-locking |
| SPECT rotation | 0.2-1 kW servo, gear to ring | absolute + incremental | brake |
| SPECT radial ×2 | 0.1-0.3 kW, acme or ball screw | motor encoder + linear absolute, pads, limits | self-locking screw or brake |
| Table lift | 0.3-1 kW, ball screw or worm | motor encoder + height sensor, limits | brake + safety nut/block |
| Table horizontal | 0.2-1 kW, belt or rack | motor + linear absolute | brake then free float |

- Self-locking condition: lead angle below friction angle, tan λ < μ/cos α. Acme and worm drives can meet it; ball screws cannot. Vibration can still unlock marginal cases.
- Firmware structure: cascaded current (10-20 kHz), speed (1-5 kHz) and position (0.5-1 kHz) loops [E]; motion states INIT, UNREFERENCED, HOMING, READY, MOVING, HOLD (brake on), ESTOP, FAULT, MANUAL_RELEASE. An independent safety monitor checks enable switch, limits, following error, encoder disagreement, overspeed, pads and brake drift, and drives STO and the brakes directly.

### Gaps
- No teardown or service manual source for actual motor types and ratings. No medical source for light curtains; IEC 60601-1 only names light barriers as an example.

## 5. Modelling

### Takeaway
Use a rigid multibody core with a few flexible modes (pallet, gantry frame, head arms), two-mass axis drives with friction and backlash, and separate co-simulated firmware. Published full models are few and weakly validated.

### Cited Findings
- 2026 preprint: 14 rigid bodies + 22 flexible modes from modal tests, 0.5-2.5 rev/s; vibration up to 62% higher near critical speeds; modal feedback cut radial vibration 38.5% and torque fluctuation 41.3%. [S, preprint, abstract only] — [Sciety](https://sciety.org/articles/activity/10.20944/preprints202601.0764.v1)
- Its quoted imbalance range, 50-300 g·mm, is suspicious: at 4 rev/s, 300 g·mm gives only ~0.0002 N [C]. Do not reuse this value.
- 2025 preprint: ADAMS rigid-body model of ring, support arm and balancing block, coupled to MATLAB/Simulink. [S, preprint] — [Preprints 202505.1485](https://www.preprints.org/manuscript/202505.1485/v1) (search extract)
- LuGre friction: F = σ0·z + σ1·z' + σ2·v; z' = v − σ0·|v|·z/g(v); g(v) = Fc + (Fs − Fc)·exp(−(v/vs)²). [S] — [arXiv 1609.07588](https://arxiv.org/pdf/1609.07588) (search extract; source within result set not individually confirmed). It misses non-local pre-sliding memory. [S] — [Multibody Syst Dyn 2023](https://link.springer.com/article/10.1007/s11044-023-09909-5) (search extract)
- Ball-screw drive as two masses with a LuGre model at each contact and a spring that includes backlash: ~3.7% maximum error against experiment. [S] — [NTU record](https://scholars.lib.ntu.edu.tw/signposting/describedby/375ef7fc-05d7-412a-b2a4-34b491882bd9) (search extract)
- MuJoCo handles joint/tendon limits, dry friction in joints and tendons, equality constraints and tendon actuation. [S] — [MuJoCo overview](https://mujoco.readthedocs.io/en/3.9.0/overview.html) (search extract)
- Chrono::FMI 9.0 supports FMI 2.0 and exports co-simulation FMUs only. [S] — [Chrono docs](https://api.projectchrono.org/9.0.0/module_fmi_installation.html) (search extract). The newer fmu-forge library covers FMI 2.0 and 3.0. [S] — [paper 2025](https://link.springer.com/article/10.1007/s11044-025-10106-9) (search extract)

### Inferences
- Multibody: M(q)q'' + C(q,q')q' + g(q) + Jᵀλ = τ.
- Two-mass axis: Jm·θm'' = Tm − Tf(θm') − Ts/N; Ts = Ks·dz(θm/N − θL, b) + Ds·(Δω); JL·θL'' = Ts − T_load. dz = dead zone of half-width b.
- PMSM: v = R·i + L·di/dt + ωe terms; T = 1.5·p·ψ·iq; cogging = Σ Tk·cos(kθ).
- Pallet: 2-3 beam modes with length-dependent EI/L³ stiffness, load position from the patient mass distribution in section 6.
- Fatigue: rainflow count + Basquin/Miner (Σ ni/Ni) for bolts, shafts and welds; L10 = (C/P)³ for ball bearings and ball screws. Bolt preload loss is worth a separate state, given the 2013 fall.
- Tool fit: MuJoCo for fast real-time closed-chain simulation with contact (rigid; use discretised joints for the pallet). Modelica for electrical + drive train + thermal with event-based friction. Chrono for flexible bodies and detailed contact. FMI to connect firmware emulator, drives and mechanics; exchange torque and encoder counts at 0.1-1 ms steps [E], with current loops kept inside the drive model.
- Suggested tests: static sag at several loads; step response matching 5 Hz/0.025; gantry torque once-per-rev; brake-drop distance; COR sine fit.

### Gaps
- No peer-reviewed, validated multibody model of a CT gantry with patient table, or of a SPECT gantry, was found. Both gantry preprints blocked full-text reading, so equations and parameters were not verified.

## 6. Standards

### Takeaway
IEC 60601-1 clause 9 gives usable numbers: support safety factors 2.5 to 8 on total load, 135 kg reference person. Motion interlock details are in paywalled particular standards, and the CT standard was replaced in December 2026.

### Cited Findings
**IEC 60601-1:2005 (3rd edition; read in the Annex A rationale of [this excerpt](https://www.ele.uri.edu/Courses/bme484/iec60601-1ed3.0_parts.pdf); check edition 3.2 for changes)**

| Situation (Table 21 as used in Figure A.17/A.18) | Case A (loads and strength known) | Case B (uncertain) |
|---|---|---|
| Not impaired by wear, elongation ≥5% (bolts, shafts) | 2.5 | 4 |
| Not impaired by wear, elongation <5% (castings) | 4 | 6 |
| Impaired by wear, no protective device (jack-screw nut, cable) | 5 | 8 |
| Impaired by wear, with mechanical protective device | 2.5 | 4 |
| The mechanical protective device itself | 2.5 | 4 |

- Total load = static + dynamic. 135 kg represents the 99th percentile adult. Edge test: 80 kg at 60 mm from the outer edge. Foot rest: 2× normal load. The dynamic sit-down test does not apply when the table is inside the gantry. Carbon-fibre X-ray/CT tables may use situation 1 instead of 2 if experience supports it. Bearings may rely on maker's data. To test a protective device, the primary support is defeated (e.g. cable cut).
- Body mass distribution over 1900 mm (Figure A.19): head 7.4%, trunk 40.7%, upper arms and forearms 4 × 3.7%, thighs 2 × 11.1%, lower legs 2 × 7.4%.
- Motion: with the operator in the loop, continuous activation (dead-man) is expected, with suitable speed and visibility. Protective measures such as collision detection or light barriers may replace it, with feedback control. An "enable" function or recessed controls guard against accidental use. Emergency stop is distinct from emergency power-off. After power loss there must be no unwanted movement and the patient must be releasable.
- Enclosure tests: 250 N for 5 s over a 30 mm circle; 0.5 kg ball from 1.3 m; stability at 10° tilt. — [601help](https://601help.com/Requirements/mechanical.html)

**CT**
- IEC 60601-2-44:2026 (edition 4, published 1 December 2026 per one listing) replaces the 2009 edition with amendments 2012 and 2016. Revised: emergency stopping for linear movement of patient support and gantry. New: warning against unexpected patient-support movement. — [Genorma](https://genorma.com/en/standards/iec-60601-2-44-2026-ed4), [ANSI store](https://webstore.ansi.org/standards/iec/iec6060144ed2026) (search extracts)
- US 21 CFR 1020.33: scan increment within 1 mm, tested with up to 100 kg over the smaller of maximum travel or 30 cm, and back; exposure ends automatically on equipment failure affecting data, with total scan time at most 110% of preset by backup timer or monitoring; operator can stop X-rays at any time in scans over 0.5 s; reset required before restart; beam-on indicators, minimum 0.5 s; reference-plane light within 5 mm. — [21 CFR 1020.33](https://www.law.cornell.edu/cfr/text/21/1020.33)

**Coordinates, performance, software**
- IEC 61217: hierarchy FIXED → GANTRY, PATIENT SUPPORT → TABLE TOP; FIXED Z up, gantry Y toward the gantry bearing. DICOM uses it where explicitly specified, except the patient system. — [DICOM PS3.3](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.8.8.25.6.html) (search extract)
- IEC 61675-1:2022 (edition 3): PET test methods. — [IEC](https://webstore.iec.ch/publication/67292). SPECT Part 2 1998+A1 is withdrawn; IEC 61675-2:2015 covers planar, whole-body and SPECT gamma cameras. — [IEC](https://webstore.iec.ch/publication/5715) (search extracts)
- IEC 62304 classes: A no injury possible, B non-serious injury, C serious injury or death, judged after risk controls outside the software; C adds detailed design and more unit verification. A draft revision with two classes is reported. — [Johner Institute](https://blog.johner-institute.com/iec-62304-medical-software/safety-class-iec-62304/) (search extract)

### Inferences
- [C] 227 kg rating, 100 kg moving top [E], no safety nut: a wear-prone screw nut needs 5 × 327 kg ≈ 16 kN (case A) or 8 × ≈ 26 kN (case B), applied to the reflected screw force, plus dynamic load. Adding a safety nut lowers the factor to 2.5/4, which explains its common use.
- Table lift and SPECT radial motion can crush a patient, so treat their control software as class C unless independent hardware limits the harm. ISO 14971 supplies the hazard → sequence → control chain; the recalls in section 7 are ready-made entries.
- General knowledge, not verified here [E]: IEC 60601-1-2 covers EMC (test that disturbances and brown-outs cause no motion); 60601-1-3 radiation protection; 60601-2-28 X-ray tube assemblies; 60601-2-54 radiography/radioscopy equipment, a design reference rather than the CT standard. ISO 13849 and IEC 61508 are not required by 60601 but give the PL/SIL method; PL d, category 3 is a reasonable target for vertical and radial axes.
- Radiation interlock to emulate: X-ray enable = rotor at speed AND encoder valid AND table motion as planned AND door/emergency chain closed AND no data fault; any loss removes high voltage in hardware and latches until reset.

### Gaps
- Exact clause text and numbers for 9.2 (gaps, overtravel, stopping), 60601-2-44 edition 4, 60601-1-3, -2-28 and -2-54 were not accessible. Buy or consult these before claiming conformity.

## 7. Recalls and failure cases

### Takeaway
Real cases cover structure, transmission, brake, software and human/service causes. The worst are falling detector heads (one death) and uncontrolled table descent.

### Cited Findings

| Case | What happened | Fault to inject |
|---|---|---|
| [GE Infinia Hawkeye 4, 2013, Class I](https://www.itnonline.com/article/patient-killed-during-nuclear-imaging-scan) | Loose camera-to-gantry bolts; head fell; one patient death in June 2013. Extended to nearly all of the firm's SPECT lines, ~3,400 systems per [Radiology Business](https://radiologybusiness.com/node/58279) (search extract) | Bolt preload decay → joint stiffness loss → separation |
| [Philips Forte, 2019](https://www.itnonline.com/article/philips-forte-gamma-camera-recalled-possibility-crushing-patient) | 660 lb head could detach without warning; 852 US units; Class I | Mount fracture |
| [GE Discovery NM/CT 670 ES, Z-0894-2025](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRes/res.cfm?id=211942) | Moved without detector support; mount overload; 17 units for this record; open | Hidden prior damage |
| [Philips BrightView, Z-1481-2013](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=118087) | Unexpected detector motion after mechanical assembly failure; 505 units | Drive-train break |
| [Siemens Symbia Intevo Excel, Z-0913-2015](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=129665) | Unintended radial motion, compression risk; design; 6 systems | Radial runaway or brake slip |
| [Siemens Symbia S, Z-1648-2009](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=80492) | Automatic collimator change with patient on bed; collision; software; 152 units | Missing state interlock |
| [Philips BrightView XCT, Z-2736-2016](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRes/res.cfm?id=148704) | Head can touch patient in non-contour, non-circular scan; setup script defect; 424 units | Wrong trajectory file |
| [Philips BrightView, Z-0677-2024](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRes/res.cfm?id=205007) | Gap between table and detector traps limbs in pre-programmed motion; 687 units | Trapping-zone geometry |
| [Philips CT Big Bore, Z-2597-2025](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRes/res.cfm?id=215655) | Couch may drop to lowest position; ball screw misaligned after replacement; 33 units | Service misalignment → screw failure |
| [Philips MX8000, Z-2914-2011](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=101478) | Vertical brake hub defect; downward motion with patient; 412 units | Brake torque lost, encoder still valid |
| [GE Revolution CT, Z-1915-2016](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=146710) | Cradle descends by itself after activation with large patients; 197 units | Overload, insufficient holding torque |
| [GE CT/e, HiSpeed, Z-0269-05](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?ID=35602) | Hydraulic cylinder upper shaft failed (inadequate material); table fell; 1,150 units | Shaft fatigue fracture |
| [GE PET/CT tables, Z-1511-2022](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=194250) (search extract) | Table drops when wrong screws are removed in service | Service-state error |

All are FDA Class II except where Class I is stated.

### Inferences
- Priority fault list: brake slip on lift; screw/nut or shaft break with safety nut present or absent; bolt preload loss; encoder freeze, jump or disagreement; belt slip or break; collision pad stuck open; limit switch welded; emergency stop during fast helical feed; power loss while moving; sag with 227 kg; imbalance after tube replacement; wrong workflow state during collimator exchange.
- Key lesson for firmware: several failures leave motor-side feedback looking healthy. Load-side position sensing and a brake drift test are needed to detect them.

### Gaps
- MAUDE individual reports were not searched; recall quantities are per FDA record and may not equal total affected units.
