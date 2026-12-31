# Control architecture, embedded firmware, data electronics and co-simulation of a CT + SPECT + PET scanner

Status December 2026. Evidence tags: **[read]** = page or document text was read (web pages through an extraction tool, PDFs as extracted text); **[snippet]** = only a search excerpt was seen, verify before quoting; **[local]** = read in the repository. Patents show what was disclosed, not what a given product ships. Everything under "Inferences" is a design proposal or own arithmetic, not a sourced fact.

## 1. Subsystem partition, controllers, buses

### Takeaway
Public sources agree on a split into operator console, stationary gantry controller (table, rotation), rotating controller (generator, DAS, collimator), separate raw-data link, and PC-based reconstruction. The best public documents are a dual-head SPECT service manual (PC/104 gantry computer, CAN servo drives, named modes) and a CT patent that names the boards. No public CAN message map of a clinical CT was found, so the object dictionary must be designed, with CiA 412 and 425 as pattern.

### Cited Findings
**CT**
- Board-level split in one disclosed CT: stationary **TGP** board is main controller of table and gantry and relays console commands to the rotating **OGP** board, which instructs the DAS and the X-ray generator. DAS = CAM (current to voltage, digitise), DDP (offset correction), CIF (control, sync with OGP). Console to TGP is a LAN-type cable; TGP to OGP goes over cables and slip ring; raw data has its own path **[read]** — [US20140215280A1](https://patents.google.com/patent/US20140215280A1/en)
- Raw path there: DAS, fibre, RF transmitter, slip ring, RF receiver, fibre (about 20-100 m), console interface card. Data gets FEC, view packing and serialisation. An on-rotor cyclic backup memory allows retransmission of bad packets by sequence number after the scan **[read]** — [same patent](https://patents.google.com/patent/US20140215280A1/en)
- Classic functional split: computer, table motor controller, X-ray controller (power and timing), gantry motor controller (speed and position), DAS, image reconstructor, storage **[read]** — [US6977984B2](https://patents.google.com/patent/US6977984B2/en)
- One master motion controller on the stationary side drives rotor, vertical and horizontal axes over one network that also crosses the slip ring to a rotor encoder. **EtherCAT or CANopen** are named; synchronised PDOs are used; the master alternates polling of rotor and table encoders. No cycle time is given. Patent lapsed in 2020 **[read]** — [US9420980B2](https://patents.google.com/patent/US9420980B2/en)
- A gantry network based on **Serial RapidIO** switches: master endpoint on the gantry control board, about 125 MHz master clock, 2.5-5 Gb/s stream, component clocks recovered from the stream and cleaned by a PLL, counters aligned with ping-type packets **[read]** — [US9547333B2](https://patents.google.com/patent/US9547333B2/en)
- Contactless rotary joints are described with more than 100 kW power and data in the 10 Gbit/s range **[snippet]** — [EP2954844B1](https://patents.google.com/patent/EP2954844B1)
- Photon-counting CT: patent background figures of about 80 GB/s raw against a slip ring of up to 4 GB/s **[snippet]** — [US12290388](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/12290388). A 2026 research prototype claims 320 Gbit/s transfer **[snippet]** — [Varex GigaCT white paper](https://www.vareximaging.com/wp-content/uploads/2026/05/Giga-CT-White-Paper-1.pdf)
- A discrete-event (SimEvents) model of a photon-counting CT was used to study task timing and resource use across control, software and networks **[snippet; the page refused access]** — [INCOSE 2026](https://www.incose.org/wp-content/uploads/2026/01/Presentation-40.pdf)

**SPECT** (all from the 216-page dual-head camera service manual, 2006 **[read]** — [IAEA-hosted DH-V manual](https://nucleus.iaea.org/sites/nuclear-instrumentation/Shared%20Documents/Mediso%20GC%20manual/DH-V%20Service%20Manual%201.02.pdf))
- Gantry computer is a **PC/104** running a DOS program with one ASCII configuration file per axis (two detector radii, gantry rotation, lift, pallet translate), collimator parameters, collimator exchange positions and predefined motions. Service log on a serial port, 19200 8N1; any received character returns the main status.
- Drives listed as parts: CAN servo amplifiers for gantry rotation, detector radius and table; CAN drive for the 102-degree detector lock; CAN motor controller for the third lift; a separate **safety board**; soft start; thermo controller; home, lock/limit and radius sensor boards; gantry limit switch; E-stop switches on gantry, table and console; pallet clutch, brake button and 10-turn potentiometer; encoders on rotation, radius, pallet and telescope motors.
- Collimators carry lever sensor boards with a different part per collimator type (so type is identified electrically; interpretation) and optical collision sensors behind a touch plate.
- Detector: NaI(Tl) 585 x 470 mm, 55 PMTs, computer-controlled PMT auto-tuning and distortion correction. ECG R-wave trigger is a PCI card in the console with a patient preamplifier.
- Axis data usable as plant defaults:

| Axis | Range | Resolution | Slow | Fast |
|---|---|---|---|---|
| Gantry rotation | -10 to +370 deg | 0.1 deg | 100-110 deg/min | 230-240 deg/min |
| Detector radius | 14.5 to 32 cm | 0.1 cm | 0.2 cm/s | 1 cm/s |
| Table height | 66 to 92 cm (pallet in ring) | 0.1 cm | 0.3 (printed cm/min, probably cm/s) | 1.2 cm/s |
| Pallet translate | 0 to 200 cm | 0.1 cm | not given | not given |

- Multi-detector CZT gantry: controller unit with gantry motor, table, radial detector, pivot and collimator controllers. Each head has a proximity flag BC(n); it stops on BC(n)=1 or at its assigned ring; the controller may retract it by a fixed distance after contact. Example: 12 heads, 15-degree spacing, safe ring about 8.5 mm outside contact ring **[read]** — [US9402595B2](https://patents.google.com/patent/US9402595B2/en)

**PET**
- Tree topology: detector boards, detector unit controller, coincidence interface, coincidence unit, host **[read]** — [OpenPET overview](https://openpet-developers-guide.readthedocs.io/en/stable/framework_overview.html)
- Small-animal example: 12 modules x 4 blocks, one Artix-7 per 32 channels as singles processor, central coincidence processor, control and data on the same Gigabit Ethernet **[read]** — [arXiv 1806.09117](https://arxiv.org/pdf/1806.09117)

**CANopen medical profiles**
- **CiA 412**: part 1 general and part 2 automatic X-ray collimator (both v1.0.0, 2005-12-31), part 6 dose measurement (v1.1.0, 2008-08-27). Parts 3-5 (generator, patient table, stand) are "under consideration", no version. So there is no published CiA generator or table profile **[read]** — [CiA 412](https://www.can-cia.org/can-knowledge/cia-412-canopen-profiles-for-medical-devices)
- 412-2: axes X, Y, s, omega, D in position or velocity mode; device state machine loosely coupled to the communication state machine, because the collimator must stay usable locally when CAN fails; one RPDO (command + target X-Y), one TPDO (state + actual X-Y); separate filter and light-field state machines **[read]** — [CiA 412](https://www.can-cia.org/can-knowledge/cia-412-canopen-profiles-for-medical-devices)
- **CiA 425-2 injector**: v2.4.0 (2017-11-17), v2.4.6 working draft dated 2026-10-20. 250 kbit/s; node-ID 1-15 set by five connector pins; the scanner is NMT manager; control word / status word state machine; modes monitor, tracking, control; compatibility classes 0-5; up to eight pistons; phases injection, test bolus, delay, wait; RPDO1 and TPDO1-4; safety communication per EN 50325-5 **[read]** — [CiA 425](https://can-cia.org/can-knowledge/cia-425-series-canopen-application-profile-for-medical-diagnostic-add-on-modules)
- A CAN-controlled generator exists in general radiography service literature: exposure command over CAN to an interface board, then to the kV control CPU, plus a hardware enable **[snippet]** — [CPI Indico 100](https://www.scribd.com/document/1056948705/Xray-Generator-CPI-INDICO-100-Service-Manual)

### Inferences
Proposed node set (realistic, and small enough to emulate):

| ID | Node | Side | Suggested emulated part | Main firmware modules |
|---|---|---|---|---|
| 1 | GCS, gantry controller stationary (NMT master) | stator | Cortex-M7 (STM32H7) or Zynq running Linux/RTOS | scan sequencer, NMT, heartbeat consumer, axis coordinator, fault log |
| 2 | ROT, gantry rotation drive | stator | Cortex-M4 or C2000 | FOC, speed loop, encoder, index, balance check, brake |
| 3 | TAB, table lift + horizontal | stator | Cortex-M4 | CiA 402-style axes, lift synchronisation, clutch, brake, float mode |
| 4 | GCR, gantry controller rotor | rotor | Cortex-M7 | view timing supervisor, sub-sequencer, temperatures |
| 5 | HVG, kV/mA generator | rotor | Cortex-M4 or C2000 | prep, filament, anode starter, kV loop, arc handling, exposure timer |
| 6 | COL, collimator + bowtie/filter | rotor | Cortex-M4 | 412-2 like state machine, z-tracking |
| 7 | DASC, CT DAS controller | rotor | Cortex-M + FPGA (Verilated) | gain, offset, integration period, view packing |
| 8/9 | SPH1/SPH2, SPECT heads | SPECT ring | Cortex-M4 + FPGA | radius axis, proximity, HV, PMT/SiPM tuning, event position |
| 10 | SPG, SPECT gantry + detector lock | SPECT | Cortex-M4 | rotation, head angle, collimator ID |
| 11 | PETC, PET coincidence unit | stator | Zynq/PolarFire + FPGA | clock master, coincidence sort, tag insertion |
| 12..n | PETD, detector units | stator | FPGA (Verilated) + small core | TDC, energy, crystal lookup |
| 13 | SAF, safety controller | stator | two small MCUs, or MCU + hardwired logic model | E-stop chain, door, enable, watchdog |
| 14 | GAT, ECG/respiratory | table | Cortex-M4 | R-wave detect, trigger, time stamp |
| 15 | INJ, injector | external bus | Cortex-M4 | CiA 425-2 |

- Keep three networks: motion/control CAN (or EtherCAT), a separate injector CAN at 250 kbit/s, and Ethernet/serial links for data. Keep hardwired lines outside all buses: `XRAY_ENABLE`, `ESTOP_LOOP`, `VIEW_TRIG`, `INDEX`, `GATE`.
- Suggested default COB-ID use (standard CANopen): NMT 0x000, SYNC 0x080, EMCY 0x080+id, TPDO1 0x180+id, RPDO1 0x200+id, TPDO2 0x280+id, RPDO2 0x300+id, SDO 0x580/0x600+id, heartbeat 0x700+id.
- Bus budget: an 8-byte frame is about 111-135 bits, so 0.22-0.27 ms at 500 kbit/s. SYNC every 5 ms with 8 PDOs takes about 2.1 ms, near 40% load: acceptable. A 1 ms loop does not fit, so close servo loops inside the drives and send only set-points.
- EtherCAT: patents name it, but no public CT product description was found. Start with CANopen, which the emulator already supports.

### Gaps
- No public register map, CAN identifiers or cycle times for a clinical CT, PET or SPECT.
- The electronics schematics appendix of the SPECT manual is a separate file that was not found; motor and gear data are missing.
- No EtherCAT-based clinical CT could be confirmed.

## 2. State machines, sequences and safety chain

### Takeaway
SPECT gantry modes and their transitions are documented well enough to copy. For CT, exposure sequencing must be combined from generator manuals and patents: prep, rotor and filament ready, ready with time-out, enable, exposure, termination. PET sequencing is simple: bed positions or continuous bed motion with the position written into the list-mode stream.

### Cited Findings
**SPECT modes and homing** **[read]** — [DH-V manual](https://nucleus.iaea.org/sites/nuclear-instrumentation/Shared%20Documents/Mediso%20GC%20manual/DH-V%20Service%20Manual%201.02.pdf)
- Boot: green light on = running. Then a **collision-sensor test**: both touch plates must be pressed before Normal Mode is reached.
- Normal Mode items: Manual, Home, Remove patient, Heart exam, Brain exam, Collimator 1/2 exchange. MODE steps, START runs. Manual motion needs ENABLE plus the direction button (once = slow, twice = fast): a hold-to-run scheme.
- Collision Mode: entered on touch-plate contact; MODE retests and returns to Normal, or stays if contact persists. Collision Override mode exists; Manual Override disables collision detection.
- Emergency Mode: entered by any E-stop (gantry, console, table), left by releasing it. Error Mode: hardware or software error, left by MODE after repair. Any hand-controller button halts an automatic motion.
- Every menu procedure starts with homing if positions are not valid. Homing takes "a minute or two" and may reverse direction. Calibration order is fixed: rotation, radius, pallet, height. New offset is saved only on confirmation.

**CT exposure sequencing**
- CT fluoroscopy patent, the most explicit public state chart found: prep button starts gantry/rotor/filament prep, LED blinks at 0.5 Hz and turns solid when ready; prep times out; then foot pedal enables X-ray. Filament timer allows about 90 s total beam-on. Expiry of the gantry/rotor timer stops the rotor and returns to prep. X-ray turns off within about 300 ms of pedal release; restart after 2-3 s. Table moves are deadman-controlled at about 50 mm/s, bump moves 5 or 10 mm at 5 mm/s **[read]** — [US7006592B2](https://patents.google.com/patent/US7006592B2/en)
- Generator discrete I/O: PREP input locks parameters; READY appears after about 2 s and is held for 30 s; EXPOSURE input fires; SHUTDOWN/AEC input cuts HV; FAULT output (mammography unit, not CT) **[snippet]** — [Spellman PMX70](https://www.spellmanhv.com/en/high-voltage-power-supplies/PMX70), [VMX manual](https://www.spellmanhv.com/-/media/en/Technical-Resources/Manuals/VMXMAN.pdf)
- Arc handling pattern: arc sensed by current transformer and comparator, HV held off for a quench time, then re-ramped; an arc counter latches a fault; kV and mA ramp rates are parameters **[snippet]** — [Spellman XRV manual](https://www.spellmanhv.com/-/media/en/Technical-Resources/Manuals/XRVMAN.pdf)
- Two-step start: scan start works only if "ready" was engaged within a preset time window **[snippet]** — [US4991193A](https://insight.rpxcorp.com/pat/US4991193A). Rotor start after patient positioning, with a positioning scan allowed before full rotor speed **[snippet]** — [US10722188](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/10722188)
- Tube warm-up with the gantry rotating at clinical speed **[snippet]** — [US9220466B2](https://patents.google.com/patent/US9220466B2/en). Daily QC: warm-up first, then air calibration **[snippet]** — [EANM guideline](https://pmc.ncbi.nlm.nih.gov/articles/PMC10068535/). One vendor does tube conditioning daily and air calibration weekly **[snippet]** — [Philips quick reference](https://www.documents.philips.com/assets/Addendum/20230817/fce80bbff4174e638620b0610098f43e.pdf?feed=ifu_docs_feed)

**PET/CT**
- Prototype protocol: spiral CT first (2-3 min), then PET in 6-8 bed positions, 12 cm step with 16 cm axial field (4 cm overlap), up to 10 min per bed; CT scaled to 511 keV attenuation (bone threshold about 300 HU, factors 0.53 and 0.44). Old prototype; current scanners are faster **[read]** — [US6490476B1](https://patents.google.com/patent/US6490476B1/en)
- Bed position can be read at any moment and inserted into the list-mode stream; continuous bed motion relies on this **[read]** — [same patent](https://patents.google.com/patent/US6490476B1/en)

**Safety standard**
- **IEC 60601-2-44 Edition 4.0 was published 2026-11** and replaces edition 3 (2009, A1:2012, A2:2016). Listed changes include revised linear-movement requirements for emergency stopping, warning against unexpected patient-support movement, dose check (notification, alert), dose summary as DICOM image and dose SR, and radiotherapy-planning CT **[read, preview only]** — [IEC/VDE preview](https://assets.vde-verlag.de/iec-normen/preview-pdf/info_iec60601-2-44%7Bed4.0%7Den.pdf). A draft listing still shows the European adoption as not published **[snippet]** — [iTeh FprEN](https://standards.iteh.ai/catalog/standards/clc/6ca8b18b-ab1c-4344-a3ef-b41e6b112fa9/fpren-iec-60601-2-44-2026)
- One vendor's E-stop halts gantry, table and X-ray; tilt overrun after pressing is below 0.5 degrees **[snippet]** — [Philips Technical Reference Guide](https://www.documents.philips.com/assets/Technical%20Reference%20Guide/20230227/fd25e110179c45ddb4b0afb600e16a7c.pdf?feed=ifu_docs_feed)

### Inferences
Proposed system states: `OFF > BOOT > SELFTEST > UNREFERENCED > HOMING > STANDBY > (WARMUP | CALIB) > PATIENT_LOAD > PLANNED > ARMED > SCANNING > POST > STANDBY`, with `COLLISION`, `EMERGENCY`, `ERROR`, `SERVICE` reachable from all motion states.

CT helical sequence for the scan sequencer (GCS). Times are starting assumptions to be tuned:

| Step | Action | Guard to continue | Time-out |
|---|---|---|---|
| 1 | Download protocol to all nodes by SDO, CRC echo | all nodes report same protocol CRC | 2 s |
| 2 | Table to run-up position | in position, speed 0 | 30 s |
| 3 | Rotate to set speed | within 0.1% for one turn | 20 s |
| 4 | Collimator and filter | target reached | 3 s |
| 5 | DAS offset (dark) views | mean and noise in limits | 1 s |
| 6 | PREP: filament boost, anode start | HVG READY | 3 s, ready held 30 s |
| 7 | Operator START within arm window | button edge, not level | 30 s |
| 8 | Table accelerates | constant speed before first view | run-up length |
| 9 | SAF closes enable, HVG ramps kV at start angle | kV in band within about 1 ms (assumed) | 5 ms |
| 10 | Views at VIEW_TRIG, dose integrator runs | see trip list | planned time + margin |
| 11 | kV off, table ramps down, flush DAS | last view number acknowledged | 2 s |

- Exposure enable = AND of: safety loop closed, door closed, table and gantry following error in limits, heartbeats alive, DAS ready, collimator in place, HVG ready, sequencer request, independent backup timer not expired. The HVG checks the hardwired line and the bus command separately; loss of either ends exposure.
- Trip classes: A (hardwired: E-stop, door, backup timer, over-kV/over-mA), kV off at once and motion stop; B (missed heartbeat, view trigger lost, table deviation), kV off, controlled stop; C (one arc, one bad packet), recover and log.
- Topogram: gantry parked at 0/90/180 degrees, triggers derived from **table** position rather than angle. Step-and-shoot SPECT: move, settle, open acquisition gate for preset time or counts, close, next. Overlap the settling flag, not a fixed delay.
- PET whole body: open gate on "bed in position", insert a bed tag, count until time or counts, gate closed during motion. For continuous motion, insert bed tags at a fixed period and never close the gate.
- Add fault injection for every guard; this is where emulation adds the most over hardware tests.

### Gaps
- No complete public CT helical start/stop timing chart was found; kV rise time, arc re-ramp and run-up values above are assumptions.
- The full text of IEC 60601-2-44 ed. 4 (termination, backup timer, stopping distance limits) was not accessible: buy and check before fixing limits.

## 3. Clocks, triggers and synchronisation

### Takeaway
CT views are triggered by angle, not time: a gantry encoder feeds a PLL and a fractional divider. PET needs one distributed system clock and coarse/fine time stamps. Joining the modalities needs one common time base plus tags for bed and gantry position.

### Cited Findings
- Published CT example: **106,496 encoder pulses per turn, 984 views per turn**, ratio 108.23. Encoder frequency varies about +-10%, PLL output about +-5%, and a 64-cycle moving average brings the final trigger to about +-1%. First trigger of each turn must repeat within 10% of a view **[read]** — [US6574301B1](https://patents.google.com/patent/US6574301B1/en)
- FPGA-suitable digital PLL: prescaler, phase/frequency detector, accumulator-type oscillator, then a "remainder fix" fractional divider: 10,000 pulses per turn to 984 views uses 10 + 20/123. Missing pulses are filled by a one-shot; an ignore window rejects double pulses **[read]** — [US8085075B2](https://patents.google.com/patent/US8085075B2/en)
- An absolute reference sensor anchors encoder pulses to an angle; view trigger generated from encoder output **[snippet]** — [WO2010047380A1](https://patents.google.com/patent/WO2010047380A1/ja)
- Table position is stored with each view, or only every Nth view (example N = 8, 5, 6) and interpolated, because encoders in many systems were too slow for every view **[read]** — [US6977984B2](https://patents.google.com/patent/US6977984B2/en)
- PET: coordinator distributes a low-jitter 160 MHz clock; events carry a 10-bit clock-cycle ID; coincidence if IDs are within 2 cycles; with 30 ps TDC bins the jitter budget was set at 10 ps **[read]** — [TT-PET DAQ](https://arxiv.org/pdf/1812.03958)
- OpenPET: 80 MHz system clock, 40 MHz ADC clock, "time slices" of 100 ns (32-bit words) or 200 ns (64-bit words); only singles within the same slice can be paired **[read]** — [OpenPET specifications](https://openpet-developers-guide.readthedocs.io/en/latest/specifications.html)
- Clock can also be recovered from the data links, calibrating each link's latency, instead of a clock tree **[snippet]** — [UPV paper, TNS 2014](https://riunet.upv.es/bitstream/10251/46106/2/Paper%20TNS%202014.pdf)
- EtherCAT distributed clocks: synchronisation error below 100 ns and cycles below 50 us reported in one accelerator paper **[snippet]** — [ICALEPCS 2017](https://accelconf.web.cern.ch/icalepcs2017/papers/mocpl05.pdf)

### Inferences
- View timing: at 0.5 s per turn, 984 views gives 508 us per view, and the 106,496-pulse encoder gives 213 kHz, or 4.7 us per edge.
- So do not send encoder edges through the MCU emulator. Model encoder, PLL and divider in the FPGA model or as an analytic angle function that yields the exact view time; give the MCU only index, view count and lock status.
- One 64-bit time base, 1 ns LSB on the control side, distributed at scan start by SYNC. PET keeps ps offsets inside a time block. Tags: `TIME` (1 ms), `BED` (position and velocity), `GANTRY` (angle), `GATE` (R-wave or respiratory phase), `STATE` (scan segment).
- View header proposal: scan ID, view number, angle count, table count, kV and mA measured, integration time, focal-spot index, z-collimation, status bits, CRC.

### Gaps
- Real distribution schemes and jitter of current clinical PET/CT are not public. White Rabbit use in a PET product was not found.

## 4. Data path: FPGA functions, rates, list mode, reusable designs

### Takeaway
The chain is well documented: digitise, integrate, position and energy, crystal lookup, energy window, time correction, coincidence, tagging, storage. OpenPET is the closest reusable architecture but is old, gated by registration, and its licence was not established. PETSIRD (Apache-2.0) is the best open list-mode output format and already has bed and gantry motion blocks.

### Cited Findings
**Singles processor** **[read]** — [arXiv 1806.09117](https://arxiv.org/pdf/1806.09117)
- Artix-7, 32 channels, 125 MHz pipeline, 1,000,000 events/s. Steps: Anger-type centre of gravity to 9-bit x and 9-bit y plus 4-bit depth, 512 x 512 crystal lookup, photopeak scaling to 511 keV per crystal, per-crystal time offset, energy filter, packet with module/block ID and data type, token ring over four block FIFOs, UDP.
- Same logic has modes: regular packets, flood-map histogram, energy-spectrum histogram (online or offline). Lookup tables are loaded over Ethernet. Lookup and histogram memory totals about 25 Mbit.

**Coincidence chain** **[read]** — [TT-PET](https://arxiv.org/pdf/1812.03958)
- 50 MBq source: 19.2 MHz singles, 10 MHz coincidence candidates, about 2.4 MHz after geometry cuts, 1.7 Gbit/s. Front-end boards buffer events in DDR3 and send only IDs; the central processor requests full data for matches, and rejects pairs in the same or neighbouring modules. Triggerless mode also possible. They tested the full read-out chain by HDL test-bench emulation.

**OpenPET** **[read]** — [specifications](https://openpet-developers-guide.readthedocs.io/en/latest/specifications.html), [overview](https://openpet-developers-guide.readthedocs.io/en/stable/framework_overview.html)
- Up to 4 singles per slice per detector board, about 40 million/s; about 320 million/s into the coincidence unit; the host link is the limit (measured 330 Mbit/s on USB).
- Command = 80 bits: 16-bit ID, 16-bit source, 16-bit destination (board, unit, multiplexer fields, flags, broadcast), 32-bit payload; only the host initiates. A Nios II soft core loads FPGA images, executes commands, monitors rates. FPGA TDC options: wave union or multiphase.
- Last release found is v2.3.2, 3 May 2017; registration is needed to download **[snippet]** — [openpet.lbl.gov](https://openpet.lbl.gov). "Open source" is stated, but **no licence name was found**.

**List-mode formats**
- PETLINK: 64-bit packets carrying either an event or a tag; 32-bit variants exist **[snippet]** — [Jones & Moor](https://www.semanticscholar.org/paper/PET-Data-Acquisition:-Preparing-PETLINK-for-the-Jones-Moor/b2e45ef77e94efa520eea6f39777fff5bc60527b). Elapsed-time tags of 1 ms **[read]** — [US8170855B2](https://patents.google.com/patent/US8170855B2/en)
- **PETSIRD**: repository licence Apache-2.0; C++, Python, MATLAB; model written in yardl **[read]** — [GitHub](https://github.com/ETSInitiative/PETSIRD). Stream = header + time blocks of type Event, WeightedEvent, ExternalSignal, BedMovement, GantryMovement, DeadTime, SinglesHistogram **[read]** — [Protocol.yml](https://raw.githubusercontent.com/ETSInitiative/PETSIRD/main/model/Protocol.yml). Single = detection bin + ps offset in block; coincidence = two bins + TOF index **[read]** — [Events.yml](https://raw.githubusercontent.com/ETSInitiative/PETSIRD/main/model/Events.yml)
- Python package 0.7.2, so still pre-1.0 **[snippet]** — [PyPI](https://pypi.org/project/petsird/). Converter from GATE ROOT files and I/O in STIR, CASToR and PyTomography were reported from a hackathon **[snippet]** — [JNM abstract](https://jnm.snmjournals.org/content/65/supplement_2/241285)
- CT projections: **DICOM-CT-PD** stores geometry and flying-focal-spot fields in private tags **[snippet]** — [PMC4644156](https://pmc.ncbi.nlm.nih.gov/articles/PMC4644156). A single-file variant reads faster **[snippet]** — [SPIE 12931](https://journals.spiedigitallibrary.org/conference-proceedings-of-spie/12931/129310B/A-single-file-implementation-of-the-DICOM-CT-PD-raw/10.1117/12.3001672.full)

### Inferences
- CT rate example: 64 rows x 900 channels x 16 bit x 1968 views/s = 1.8 Gbit/s, plus overhead: one 2.5-5 Gb/s serial link. A 20-turn scan at 0.5 s is about 2.3 GB.
- PET rate example: 50 million singles/s x 64 bit = 3.2 Gbit/s; 5 million coincidences/s x 64 bit = 320 Mbit/s, or 12 GB for 5 minutes. SPECT is trivial: 200 kcps x 64 bit = 13 Mbit/s.
- FPGA blocks worth writing as real HDL, because firmware talks to them: view-trigger PLL, DAS integrator control with FIFO and CRC, SPECT position/energy unit, singles packetiser, coincidence sorter with delayed window, tag inserter, DMA. Model TDC delay lines, SiPM pulses and transceivers behaviourally: their result depends on analogue timing that RTL simulation does not show.

### Gaps
- Licence of OpenPET firmware; an open TDC core with a clear licence was not found in one search. Exact PETLINK bit fields were not retrieved.

## 5. Co-simulation across nanoseconds to minutes

### Takeaway
Run real firmware in lockstep with millisecond-to-100-us plant models, and let detector physics cross the boundary as batches of time-stamped events or count rates, never as individual interrupts. Commercial precedent exists: a patented system replays list-mode data at controlled rates in place of a PET gantry. No published emulation of a complete CT, PET or SPECT with real controller firmware was found.

### Cited Findings
**Renode**
- Virtual time resolution 1 ns; the time source grants fixed quanta, then all nodes stop for a synchronisation phase in which inter-node messages are processed. CPU speed is set in MIPS (default 100) **[read]** — [Time framework](https://renode.readthedocs.io/en/latest/advanced/time_framework.html)
- External Control API (C client): `renode_run_for`, set quantum (default 100 us), ADC, GPIO, system bus, CAN and SPI, with callbacks; GPIO callbacks and changes act at the next synchronisation point; socket or in-process transport **[read]** — [External control](https://renode.readthedocs.io/en/latest/api-description/external-control.html)
- HDL co-simulation: DPI over TCP sockets (Verilator, VCS, Questa; AHB, APB3, AXI4, AXI4-Lite) or Verilator-only library linked at run time (APB3, AXI4, AXI4-Lite, Wishbone, CFU). GHDL is not mentioned **[read]** — [Renode HDL docs](https://renode.readthedocs.io/en/latest/advanced/co-simulating-with-an-hdl-simulator.html)
- Versions: 1.16.0 (2025-08-02) shared co-simulation connections and SystemC CPU model; 1.16.1 (2026-02-16) bus access by external control; 1.17.0 (2026-09-06) CAN in external control, shared library build, native SystemC; **1.17.1 (2026-11-23)** in-process external control, GPIO links and remote bus peripherals between Renode instances, CAN analyser with DBC decoding **[local]** `externals/renode/CHANGELOG.rst`; also [releases](https://github.com/renode/renode/releases) **[read]**
- Four STM32L5 ECUs on a shared virtual CAN-FD bus, driven by an external driving simulator through SocketCAN: closest published pattern for many firmware nodes plus a physics world. The article does not explain time alignment **[read]** — [Antmicro, August 2026](https://antmicro.com/blog/2026/08/toyota-ramn-and-carla-in-renode)

**Other tools**
- Verilator 5.054, 1 November 2026, LGPL-3.0 or Artistic-2.0 **[read, secondary]** — [Wikipedia](https://en.wikipedia.org/wiki/Verilator)
- GHDL: GPL-2.0; co-simulation through VPI and VHPIDIRECT; Yosys plugin is experimental **[read]** — [GitHub](https://github.com/ghdl/ghdl)
- FMI 3.0.2 is the latest 3.0 maintenance release, no new features (27 November; year not shown, probably 2024) **[read]** — [releases](https://github.com/modelica/fmi-standard/releases). FMI 3 has co-simulation, model exchange and scheduled execution, and clocks for exact event times **[snippet]** — [FMI 3.0 clocks paper](https://ecp.ep.liu.se/index.php/modelica/article/view/179)
- HELICS 3.7.1, 21 November 2026 **[read]** — [releases](https://github.com/GMLC-TDC/HELICS/releases)

**Imaging precedents**
- **PET gantry simulator**: list-mode files (recorded or synthetic) are replayed through an FPGA card in place of the scanner. 1 kHz to 1-8 MHz event rate; fixed-interval or Poisson-like release (random number against a threshold, 33 MHz); tags every 1 ms carry the rate; repeatable to the packet; covers gated, continuous-bed, TOF and dynamic studies. Real detectors still needed for final validation **[read]** — [US8170855B2](https://patents.google.com/patent/US8170855B2/en)
- **FPGA SiPM emulator** (2026): photon hits from simulation, 0.8 ns bins, up to 55 million non-empty bins/s per channel, within 1.8% RMS of a measured pulse shape **[read, abstract]** — [arXiv 2607.00841](https://arxiv.org/abs/2607.00841); proposed for hardware-in-the-loop tests of DAQ firmware **[snippet]**
- **rosct**: industrial CT control on ROS 2; source, detector and axes are nodes; the X-ray simulator aRTist replaces them and the same scan scripts run on real or simulated hardware unchanged. Notes that large images over topics are a bottleneck, so images are stored at the detector node **[read]** — [iCT 2024 paper](https://doi.org/10.58286/29247). Availability of rosct source was not stated.

**Local assets** **[local]**
- The repository already has a co-simulation orchestrator with multi-rate scheduling and checkpoints (`embeddyn/mechatronics/orchestrator.py`), fault injection, Renode adapters, FMI 3.0 export, and a CAN bridge to host CANopen software (`renode_can/`). Its README states that the control server accepts one client at a time, so GUI bridge and plant coupling cannot share a connection. STM32H7 and Zynq-class platform files are present or supported.
- `research_notes/Machine emulation to multiphysics/coupling_methods.md` already covers FMI, preCICE and reduced models.

### Inferences
Three-layer time scheme:

| Layer | Step | Contents | Coupling |
|---|---|---|---|
| Firmware + control bus | 100 us quantum (10-20 us for current loops) | Renode nodes, CAN hub | `run_for` lockstep |
| Mechanics, thermal, HV average | 0.1-1 ms; thermal 10-100 ms | FMU or Python plants | exchange at quantum |
| Detector physics | batch per view (0.5 ms) or per time block (1-10 ms) | pre-computed or GPU photon model | shared memory buffers + descriptor |

- **Batch rule**: per block, draw N from Poisson(rate x T), assign sorted times, write to a ring buffer that the DAS/PET FPGA model reads by DMA. Firmware sees FIFO level, block-complete interrupt, rate counters and error bits: the same registers as the real device.
- Dead time and pile-up inside a batch: apply analytically (paralyzable or non-paralyzable model) or by event-ordered thinning before handing over. Keep randoms by pairing singles, or add them at rate 2 x tau x S1 x S2.
- **Two-speed operation**: (a) RTL mode, about 1-10 ms of scanner time with real HDL for verification of sorting, FIFO overflow and tags; (b) functional mode, a C++/Python model with the same register map for whole scans. Check (b) against (a) on the same events.
- **Expected cost**: 1 s at 100 MHz is 10^8 HDL clock cycles, so whole scans in RTL mode take minutes to hours or more. Measure on the target design. Skip idle time: gate clocks or fast-forward when FIFOs are empty.
- Exposure edges, E-stop and view triggers need better than 100 us accuracy. Compute exact event times in the plant and pass them as time stamps, or shorten the quantum only in a window around the edge.
- Latency error is one quantum per crossing: a hardwired trip modelled through GPIO at 100 us may act up to 100 us late. Put the enable chain inside one emulated machine or HDL block if this matters.
- **Record/replay**: record all boundary traffic (bus, GPIO, buffers with virtual time). Replay gives quick regressions of a single node without the other nodes. Never use wall-clock time in models; fixed random seeds per block make runs repeatable and parallel.
- **Time dilation**: long SPECT/PET acquisitions are quiet for firmware. Run the first and last seconds of each bed position in full and fast-forward the rest with rates only; the images can still use full event statistics computed offline from the recorded motion and gate log.
- For image realism, separate concerns: firmware run gives the *actual* trajectory, timing, kV/mA and gate log; the image chain then simulates photons along that log. Errors in firmware (late kV, wrong table speed) appear as real artefacts.
- For VHDL cores: no direct Renode route was found. Options: synthesise to a netlist and Verilate, use mixed-language commercial simulator through DPI, or run GHDL as a separate process behind a bus bridge. Prefer Verilog/SystemVerilog for new blocks.
- FMI suits plants; HELICS gives no clear advantage on one machine.

### Gaps
- No benchmark for Renode with about 12 firmware nodes plus Verilated blocks; needs a pilot.
- No publication on full firmware emulation of a clinical imaging scanner found (absence in a limited search).

## 6. Host side: console, DICOM, IHE, open tools

### Takeaway
The host side can be built almost fully from open tools: worklist from Orthanc, objects with pydicom/highdicom, viewing in 3D Slicer or OHIF. Raw data has no standard DICOM form for list mode; use PETSIRD and DICOM-CT-PD, or the generic Raw Data object.

### Cited Findings
- Raw Data Storage SOP class 1.2.840.10008.5.1.4.1.1.66; PET Image 1.2.840.10008.5.1.4.1.1.128; Enhanced PET 1.2.840.10008.5.1.4.1.1.130 **[snippet]** — [DICOM PS3.4](https://dicom.nema.org/medical/Dicom/current/output/chtml/part04/sect_B.5.html)
- NM objects are always multi-frame. Tomo needs the Rotation Information Sequence (0054,0052) with angular step and direction; table traverse mode is STEP AND SHOOT, CONTINUOUS or ACQ DURING STEP, which maps directly to firmware scan modes **[snippet]** — [PS3.3 C.8.4](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.8.4.12.html), [C.8.4.8](https://dicom.nema.org/medical/dicom/2024c/output/chtml/part03/sect_C.8.4.8.html)
- IHE: Radiation Exposure Monitoring uses persistent dose SR because MPPS messages are not stored **[snippet]** — [IHE REM](https://wiki.ihe.net/index.php/Radiation_Exposure_Management). REM-NM: the radiopharmaceutical administration system creates the dose report and the camera reads it; hybrid PET/CT supports both **[snippet]** — [REM-NM](https://wiki.ihe.net/index.php/Radiation_Exposure_Monitoring_for_Nuclear_Medicine)

| Tool | Version found | Licence | Source |
|---|---|---|---|
| Orthanc server | 1.13.1, 17 Nov 2026 [snippet, secondary] | GPL-3.0-or-later (SUSE listing) | [Wikipedia](https://en.wikipedia.org/wiki/Orthanc_(server)), [SUSE](https://packagehub.suse.com/packages/orthanc) |
| Orthanc worklist plugin (REST API, database or folder) | not stated | AGPL-3.0+ [read] | [Orthanc Book](https://orthanc.uclouvain.be/book/plugins/worklists-plugin-new.html) |
| pydicom | 3.0.2, 19 Mar 2026 [read] | MIT | [PyPI](https://pypi.org/project/pydicom/) |
| highdicom | 0.29.1, 4 Dec 2026 [read] | MIT | [PyPI](https://pypi.org/project/highdicom/) |
| dcm4chee-arc-light | 5.35.2, 15 Oct (year not shown) [read] | dcm4che toolkit MPL 1.1 [snippet, secondary] | [GitHub](https://github.com/dcm4che/dcm4chee-arc-light/releases) |
| OHIF Viewer | 3.14.0, 17 Dec (year not shown) [read] | MIT [snippet] | [releases](https://github.com/OHIF/Viewers/releases), [repo](https://github.com/OHIF/Viewers) |
| 3D Slicer | not checked | BSD-style [snippet] | [About](https://slicer.readthedocs.io/en/latest/user_guide/about.html) |

### Inferences
- Console flow: worklist query, patient registration, protocol selection, dose check, scan control, reconstruction queue, send images and dose SR, MPPS complete.
- Orthanc (GPL) and its worklist plugin (AGPL) are best run as separate services over DICOM and REST, not linked in.
- Console-to-gantry link: a small request/response protocol over TCP with protocol CRC, sequence numbers and a heartbeat. ROS 2 is proven for research CT but adds weight; keep it optional.
- Test objects to produce: CT Image, localizer, CT dose SR, NM TOMO and GATED TOMO, PET Image, Raw Data.

### Gaps
- IHE NM Image profile and Scheduled Workflow details, and how vendors store PET list mode in DICOM, were not confirmed.

## 7. Standards and what a simulator can contribute

### Takeaway
An emulator can support software verification (IEC 62304) and reduce hardware test time, especially for fault cases, but it does not replace testing on real equipment. FDA's 2023 modelling guidance covers the physics models and names hardware-in-the-loop as an example; the emulated electronics are better handled as a validated test tool.

### Cited Findings
- **IEC 62304**: edition 1 with amendment 1 (2006 + 2015) remains authoritative **[snippet]** — [VDE](https://www.vde.com/topics-en/health/consulting/software-life-cycle-for-medical-devices-iec-62304). Edition 2 is a draft: classes A/B/C become two process rigour levels, title becomes health software, cybersecurity refers to IEC 81001-5-1 **[read]** — [VDE on edition 2](https://www.vde.com/topics-en/health/expertise/iec-62304-edition-2-changes). Timing conflicts: VDE expected a second committee draft in August 2026; another source says the final draft stage began in May 2026 with publication in 2027; a third claimed August 2026 publication **[snippet]** — [Jama](https://www.jamasoftware.com/blog/webinar-recap-iec-62304-edition-2-what-to-expect-and-why-it-matters/), [Critical Software](https://criticalsoftware.com/en/newsroom/iec-62304-edition-2-changes). Treat as unpublished until seen in the IEC webstore.
- IEC 60601-1 clause 14 gives the life-cycle framework for programmable electrical medical systems; IEC 62304 does not cover validation and final release of the device **[snippet, secondary]** — [slide deck](https://www.slideshare.net/slideshow/software-validation-test-iec-62304/284609265)
- **IEC 81001-5-1:2021** is in FDA's recognised standards database **[snippet]** — [FDA database](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfStandards/results.cfm?title=524B). FDA premarket cybersecurity guidance was revised in February 2026, replacing the June 2025 version **[snippet]** — [DLA Piper](https://www.dlapiper.com/en-us/insights/publications/2026/02/fda-issues-revised-cybersecurity-premarket-submission-guidance)
- **FDA CM&S credibility guidance** (final, November 2023): for first-principles models; not for standalone statistical or AI models, and it sets no required credibility level. It lists *hardware-in-the-loop testing of a physiological closed-loop control device on an in silico patient* as an example of in silico device testing. Evidence categories include code verification (1), calibration (2), bench validation (3), in vivo validation (4), population-based validation (5), model plausibility (7), and calculation verification (8). For models inside device software, model verification is distinct from software verification **[read]** — [FDA PDF](https://www.fda.gov/media/154985/download)
- ASME V&V 40 is FDA-recognised; required credibility grows with model influence and consequence of a wrong decision **[snippet]** — [FDA recognition entry](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfstandards/detail.cfm%3Fstandard__identification_no%3D38534)
- FDA General Principles of Software Validation (2002): system-level testing shows behaviour in the intended environment, and "simulation and/or testing at (potential) customer locations may be utilized" depending on circumstances; user-site testing uses the actual hardware and software **[read]** — [FDA PDF](https://www.fda.gov/media/73141/download)
- FDA Computer Software Assurance guidance, current version February 2026, applies to production and quality-system software **[snippet]** — [FDA](https://www.fda.gov/media/188844/download)

### Inferences
| Evidence | Emulator contribution | Still needs hardware |
|---|---|---|
| Unit and integration tests of firmware | strong: real binary, repeatable, coverage and trace | compiler/target check on silicon |
| State machines, protocol, time-outs | strong, including all abort paths | bus electrical faults, EMC |
| Risk-control verification (enable chain, lost heartbeat, stuck encoder) | strong for logic; fault injection that is unsafe on a real scanner | response times, stopping distance, hardwired path |
| Timing | indicative only: Renode CPU speed is a set MIPS value, not cycle-accurate | worst-case execution time, jitter |
| Security | fuzzing of CAN, Ethernet and DICOM; update and rollback tests | hardware security features |
| Image quality | relative, artefact causes, algorithm tests | phantom measurements |

- Practical steps: state a context of use for each test; list which peripherals are modelled and which are stubs; run a small "correlation set" on both emulator and board; version-lock emulator, models, seeds; keep trace from requirement to test to risk control.
- The project itself is a simulator, not a medical device. State clearly that outputs are not for diagnosis, and do not claim compliance.

### Gaps
- No primary text on how regulators treat emulator-only evidence for IEC 60601-1 clause 14. IEC 62366 was not researched beyond its being in scope: the simulated console can host formative usability tests, but this is inference. Exact clauses need the purchased standards.

## 8. Suggested build order

### Takeaway
Start with one vertical slice, SPECT motion plus events, because its public documentation is best and its data rates are low; then CT exposure chain; then PET coincidence.

### Cited Findings
- SPECT gantry modes, axes, sensors and calibration order are public **[read]** — [DH-V manual](https://nucleus.iaea.org/sites/nuclear-instrumentation/Shared%20Documents/Mediso%20GC%20manual/DH-V%20Service%20Manual%201.02.pdf); CT boards and view triggers from [US20140215280A1](https://patents.google.com/patent/US20140215280A1/en) and [US6574301B1](https://patents.google.com/patent/US6574301B1/en); PET chain from [TT-PET](https://arxiv.org/pdf/1812.03958)

### Inferences
1. Table + SPECT rotation + two radius axes + safety node on one emulated CAN bus; modes and homing as in the manual; step-and-shoot; list mode with tags; DICOM NM TOMO out.
2. CT: rotation drive, view-trigger PLL in Verilog, HVG and collimator nodes, enable chain with fault injection; topogram, then helical; CT-PD-like raw file.
3. PET: singles packetiser and coincidence sorter in Verilog at RTL speed, functional twin for whole scans; PETSIRD out.
4. Shared table moves between modality planes with an offset calibration; CT-based attenuation correction; gating.
5. Pilot measurement before step 2: real-time factor with 4, 8 and 12 nodes at 100 us quantum.

### Gaps
- Effort was not estimated; it depends on the pilot result.
