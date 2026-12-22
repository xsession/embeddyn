# Harness, Mechanical and RF/EMC tabs of the embeddyn Lab: what to improve for engineering work

State: 22 December 2026. Repository paths are relative to the repository root; code was read, not run.
Marks: **[page]** = the page was opened and read (through a summarising fetch tool); **[search]** = only seen as a search-result extract, check before quoting; **[repo]** = read in this repository; **[own]** = my own arithmetic or judgement.
Effort: S = days, M = one to three weeks, L = more than a month, for one developer; these are judgements, no source.
Earlier harness work is in `reports/Harness CAD real parts and features.md`; it is referred to as "the earlier report" and not repeated.

## Harness: what do dedicated tools give in practice, and what is still missing in RouteCore?

### Takeaway
Most of the paperwork layer exists now: formboard, cut list, wire labels, continuity and isolation test program, voltage drop, ampacity with grouping, fuse and contact checks. The best next steps are (1) sending currents, voltages and fuses from the Lab into the harness, because the checks exist but the Lab never feeds them, (2) a "read an unknown cable" path, and (3) a quote/build package; seals, splices and bundles as entities remain the big structural gap.

### Cited Findings

**What exists (so do not propose it)**
- 35 exports, including cut list, wire labels (one row per wire end), harness test program (continuity and isolation), cabling table (size, load, voltage drop, bundle diameter, bend radius), tools, formboard PDF/JSON, workbook XLSX, WireViz [repo] — [exporters.mjs](externals/route_core/apps/studio/server/exporters.mjs)
- Eight cabling rules `RC-CAB-001..008`: no wire size, current above capacity, voltage drop above limit, size does not fit contact, current above contact rating, voltage above connector rating, no entered length, fuse does not protect the conductor [repo] — [design-rules.mjs](externals/route_core/apps/studio/server/design-rules.mjs)
- Capacity is a thin-cylinder heat estimate at 40 °C ambient and 70 °C insulation by default, times a grouping factor (1 conductor 1.0, 3 = 0.7, 9 = 0.5, 20 = 0.38); drop limit 3 % by default; bundle diameter 1.2 × sqrt(sum d²) [repo] — [cabling.js](externals/route_core/apps/studio/public/js/cabling.js)
- 3-D bench with cable length, bends, plug direction; housings load as GLB or STL; data-sheet PDF reader for parts; terminal strips, PLC cards, cross-references [repo] — [RouteCore README](externals/route_core/README.md)
- Imports: wiring schedule CSV, KiCad netlist, WireViz, neutral netlist; command line and MCP server [repo] — [AUTOMATION.md](externals/route_core/docs/AUTOMATION.md)
- `docs/AUTOMATION.md` is behind the code: it still says 21 formats, 16 rules and "wire gauge, current and voltage ratings" open, while the code has them [repo] — [AUTOMATION.md](externals/route_core/docs/AUTOMATION.md), [design-rules.mjs](externals/route_core/apps/studio/server/design-rules.mjs)

**Status of the earlier report's twelve suggestions, checked in the code**

| # | Suggestion | Now |
|---|---|---|
| 1 | Cavity-level part model | partly: housing, contacts, mates, AWG range, outer diameter of wires; no seals, cavity plugs, strip length |
| 2 | Splices, branch points, coverings as entities | not built: a splice is only a library component, a bundle is a name on a wire |
| 3 | Lengths with per-end allowance and slack | built (`slackPercent`, `endAllowanceMm`, `setLengthStepMm`); no tolerance bands seen |
| 4 | Fit rules | wire size vs contact built; seals, plating, backshell/covering not |
| 5 | Auto-add small parts | contacts and DT wedgelocks counted; no cavity plugs |
| 6 | Mated-pin check across harnesses | not found |
| 7 | Machine cut list and tester text | generic CSVs only, no column mapping |
| 8 | Face views with viewing side | not found |
| 9 | Spreadsheet round trip | not built (XLSX import listed as open) |
| 10 | Local library with provenance | built (`checked`, PDF reader) |
| 11 | Ampacity, voltage drop, label data | built; twisted groups with pitch not found |
| 12 | KBL/VEC, 150 % variants, MCAD length | not built, except the 3-D bench's own lengths |

(all [repo]; "not found" means no hit in the server and studio sources, not a proof of absence) — [earlier report](reports/Harness%20CAD%20real%20parts%20and%20features.md), [server sources](externals/route_core/apps/studio/server)

**The missing feed**
- RouteCore's netlist importer accepts `size_mm2`, `current_a`, `voltage_v` and `fuse_a` per wire [repo] — [netlist.mjs](externals/route_core/apps/studio/server/netlist.mjs)
- The Lab's netlist writer sends only wire part, length and gauge; no current, voltage or fuse appears in it [repo] — [harness.py](embeddyn/mechatronics/gui/harness.py)
- The Lab also leaves buses out of the harness ("its cable is drawn in RouteCore") [repo] — [lab.md, Harness workspace](docs/reference/lab.md)

**What a cable shop asks for**
- NextPCB's request checklist (December 2026) wants: maker part numbers for cable-side housing **and contacts**, the mating part, whether substitutes are allowed, UL wire style, gauge, overall length with measurement reference and tolerance, each branch length, strip length, colour per wire, pin table with signal/colour/end A/end B, numbering view with pin 1 marked, label text and position, tests (continuity and shorts at least), A-620 revision and class, quantity and date; up to 5 files under 15 MB, including pdf, xlsx, csv, zip [page] — [NextPCB](https://www.nextpcb.com/blog/cable-assembly-rfq-checklist)
- Epec: a cable drawing is only fully defined with a complete BOM of every component [search] — [Epec](https://www.epectec.com/articles/best-practice-custom-cable-assembly-drawing.html)
- Vague requirements lead to "no bid" or padded prices [search; a vendor's claim] — [TeleWire](https://www.telewiretech.com/blogs/technical-resources/the-ultimate-custom-cable-assembly-design-checklist)
- IPC/WHMA-A-620 is at revision F, October 2025, replacing E of October 2022; the revision named in the order governs [search] — [bestpcbs](https://www.bestpcbs.com/blog/2026/10/ipc-620/?format=md), edition confirmed by title at [ANSI blog](https://blog.ansi.org/ansi/ipc-whma-a-620f-2025-cable-wire-harness-assembly/)

**Testing and reading unknown cables**
- CableEye draws a cable from what it measured: detects and draws in-line components and diodes when a cable is "learned", shows a netlist with resistance thresholds and wire colours, exports logged results as CSV [page]. Import/export formats for the netlist are not stated — [CAMI Research](https://www.camiresearch.com/cableeye_software.html)
- Zuken exports to Cirris and other harness testers, from plain CSV to native files [search] — [Zuken](https://zuken.com/us/product/e3series/wire-harness-design-and-manufacturing-ecosystem)

### Inferences

Improvements, in my order of value for effort:

| # | Improvement | Task it speeds up | Today | Missing | Effort | Depends on / licence |
|---|---|---|---|---|---|---|
| H1 | **Currents from the simulation into the wires.** Write `current_a` (RMS and peak), `voltage_v`, `fuse_a` per wire from a finished run, a source's rating or a typed value, with its origin shown | choosing gauge and fuse before ordering wire | rules exist, importer takes the fields, Lab sends none | the feed; a "no data" count so silence is not read as a pass | S | none |
| H2 | **Unknown-cable reader.** Paste or record a from-to continuity list (multimeter, tester CSV, or a small GPIO matrix board), group it into nets, make a harness, mark each wire "measured" or "assumed", add photo and colour | reverse engineering a machine's loom | CSV wiring-schedule import exists, needs known from/to wires | continuity-matrix input (many pins per net), evidence per wire, comparison of measured against drawn | M | matrix board firmware could use the Lab's own bench tools |
| H3 | **Test results back in.** Read the filled `harness-test-csv` or tester log, compare, store a pass/fail record with serial number | end-of-line test, incoming inspection | the program is exported with an empty Result column | import, per-unit record, resistance limits per net | S–M | tester formats unverified; start with own CSV |
| H4 | **Quote package.** One button: PDF drawing with title block, pin table XLSX, BOM incl. contacts, labels, test and acceptance page, as ZIP, with a list of what is still missing | ordering cables | all tables exist singly; contact part numbers known | completeness check against the shop's list; strip length, length tolerance, pin-1/view side, substitutes allowed, A-620 class fields | S–M | A-620 text is paid: name revision and class only, copy no criteria |
| H5 | **Seals, cavity plugs, strip length, crimp tool per contact** | sealed connectors, crimp set-up | contact and AWG range | fields, BOM lines for empty sealed cavities, tool and crimp-height fields the user fills | M | data from maker sheets, typed or read by the PDF reader; no free data set (earlier report) |
| H6 | **Splice, branch and covering entities** | real looms with branches | splice as component, bundle as a wire field | entities, splice schedule, sleeve lengths, true branch lengths | L | model change in editor-core |
| H7 | **Connector pair check**: both ends of a mate compared pin by pin, across board file, harness and second board | the classic mirrored-pinout error | connector plan knows header and plug | rule over mates; face view with stated viewing side | M | none |
| H8 | **Buses into the harness** with cable type, twist, termination, stub and length limits from the comms model | CAN/RS-485/I2C wiring | the cable model is in `embeddyn/mechatronics/comms/physical.py` (e.g. CAN 40 m at 1 Mbit/s) | passing buses on, and lengths back from the 3-D bench into the simulation | M | none |
| H9 | Column-mapped cut list and tester CSV | batch production | fixed columns | mapping profiles | S | native machine formats not documented openly (earlier report) |
| H10 | KBL/VEC export, 150 % variants | automotive suppliers | none | all | L | schema licence unchecked; do on request only |

- H1 is the clearest quick win: both halves exist and only the join is missing. [own]
- The capacity estimate should stay labelled an estimate; no standard's table was verified against it. [own]

### Gaps
- Crimp height and pull-force values, A-620 F changes, WPCS and Cirris text layouts: not found in open sources.
- EPLAN Harness proD, E3, Capital, RapidHarness were not researched again; see the earlier report. "Arena-like" PLM tools were not researched.
- No independent figures for how much time any of these features saves.

## Mechanical: which additions would make SolidCraft and the Lab's side of it more useful?

### Takeaway
SolidCraft already covers CAD, sheet metal, drawings, KiCad import with live link, scans, interference and enclosure cooling. What is missing is the join: the Lab checks boards against a plain box, not the real housing, and nothing carries connector positions, heat or cable volumes across. Tolerance stack-up is a true gap and cheap to add.

### Cited Findings

**What exists**
- KiCad `.kicad_pcb` import as an exact solid with drills, copper, silk and footprint 3-D models; the component stays linked and **Update Links** re-reads a changed board. Nets, courtyard layers and board-to-KiCad export are not there [repo] — [kicad-import.md](externals/solidcraft/docs/kicad-import.md)
- Gerber PCB insert, interference, clearance, thickness, draft, accessibility and hole-stack inspection, parameter sweep, sheet metal with bend table and flat-pattern DXF, plastic boss/lip/snap fit, standard fasteners, 3MF, send to slicer, BOM, motion studies [repo] — [features.md](externals/solidcraft/docs/features.md)
- Reverse engineering: point clouds (PLY, PCD, E57, XYZ), scan alignment, signed deviation from a body with statistics, tracing in a sketch, mesh to parametric solid (`mesh.convert`) [repo] — [point-clouds.md](externals/solidcraft/docs/point-clouds.md), [capabilities.md](externals/solidcraft/docs/capabilities.md)
- Drawings carry GD&T records, but the documentation calls them provisional and not yet checked against the standards; the GD&T drawing tool is listed as planned [repo] — [drawing-gdt.md](externals/solidcraft/docs/drawing-gdt.md), [features.md](externals/solidcraft/docs/features.md)
- Tolerance stack-up analysis and scan-against-tolerance inspection are named in RFC 0025 outside the feature itself; dimensions already know ±, limits and ISO 286 fits [repo] — [RFC 0025](externals/solidcraft/docs/rfcs/0025-model-based-definition.md)
- Heat: conjugate heat transfer, natural convection, per-part limits with pass/warn/fail; **no radiation** in the model study, properties constant [repo] — [solidcraft-multiphysics.md](docs/tools/solidcraft-multiphysics.md)
- The Lab panel offers new, add, inspect, preview, open and export; `execute` can run any SolidCraft command headless [repo] — [mechanical.py](embeddyn/mechatronics/gui/mechanical.py)
- The Lab's design rules check boards against an enclosure given as size and wall thickness only, with parts as boxes and cylinders [repo] — [physical.py](embeddyn/mechatronics/drc/physical.py), [design-rules.md](docs/guides/design-rules.md)
- The Lab has Monte Carlo and Sobol tolerance runs, but over simulation parameters, not dimensions [repo] — [tolerance.md](docs/reference/tolerance.md)

**ECAD/MCAD exchange**
- IDX is an XML exchange that carries board outline, rule areas and components as incremental changes that can be accepted or rejected, with history, comments and ownership; the usual STEP/IDF one way and DXF/SVG the other gives poor feedback [page: slides] — [FOSDEM 2026 talk](https://archive.fosdem.org/2026/events/attachments/UHBKS8-ecad-mcad-collaboration-idx/slides/267267/20260201-_awxjivw.pdf)
- KiCad's IDX work is an open merge request: it receives baselines and changes from MCAD and writes responses; it cannot yet generate a baseline or changes. "Maybe in KiCad v11 (2027)". Tested with Solid Edge. No public IDX library exists; the code is written so it could be extracted [page; state of February 2026, may have moved] — [same slides](https://archive.fosdem.org/2026/events/attachments/UHBKS8-ecad-mcad-collaboration-idx/slides/267267/20260201-_awxjivw.pdf), [merge request](https://gitlab.com/kicad/code/kicad/-/merge_requests/2341)

**Fit and tolerances**
- Connector to panel cutout usually must match within 0.5 mm or less; example: board ±0.5, connector ±0.25, cutout ±0.5 mm gives 1.25 mm worst case. Keep 2–3 mm free around mounting holes. Fix outline, holes, connector positions, height limits and cutouts before layout [page; a practitioner notebook, not a standard] — [EE notebook](https://applied-ee.github.io/ee-notebook/docs/design-development/pcb-layout-and-physical-integration/mechanical-constraints)
- The same three values as root-sum-square give 0.75 mm [own arithmetic]
- For printed housings: locate the board on one reference edge and let the others float; printed standoffs are less exact than PCB holes [search] — [AISLER community](https://community.aisler.net/t/tolerance-management-between-pcb-and-3d-printing/5540)

**Scan to CAD**
- breptile 0.2.1 (August 2026, MIT) turns meshes into STEP with planes, cylinders and spheres and reports deviation; cones, tori, fillets and free forms stay faceted [page] — [PyPI](https://pypi.org/project/breptile/)
- mesh2cad writes STEP or FreeCAD/CadQuery/OpenSCAD scripts for simple prismatic parts, not organic shapes; licence not stated in the article [page] — [Hackaday, November 2026](https://hackaday.com/2026/11/19/mesh2cad-automates-re-modelling/)

### Inferences

| # | Improvement | Task it speeds up | Today | Missing | Effort | Depends on / licence |
|---|---|---|---|---|---|---|
| M1 | **Real housing in the fit check.** Take the SolidCraft body (STEP or analysis snapshot) as the enclosure; run its interference, clearance and thickness commands headless with the board in place; show results in the Lab's design-rule list | "does it fit" before printing | box enclosure in DRC; exact checks only by hand in SolidCraft | the bridge, and one findings list | M | SolidCraft built locally |
| M2 | **Connector cutout check and generator.** From each `connectors:` entry and its placement, project the plug opening onto the wall, compare with the cutout, or cut it with a chosen allowance | housings, front panels | board connectors with part numbers; RouteCore has connector sizes | connector position and direction in the board file, opening shapes, plug-insertion and finger room | M | sizes marked guessed or confirmed |
| M3 | **Tolerance stack table.** Named chain of dimensions with ±, worst case and RSS, optional Monte Carlo, margin against a gap | connector to cutout, light pipe, button, screw stack | fits and tolerances in dimensions; Monte Carlo engine in the Lab | the chain and its report | S–M | none; reuse `embeddyn/mechatronics/tolerance.py` |
| M4 | **Heat hand-over.** Mean loss per part from a run into the Multiphysics study by part name; part temperature back into the simulation and the wire ambient of RouteCore | derating, sealed boxes | both ends exist | name mapping, loss table, return path | M | state clearly: no radiation, so sealed passive boxes read too hot |
| M5 | **Board to housing change report.** On **Update Links**, list what moved: outline, holes, connectors, tallest part per area | board revision B in housing A | link and rebuild exist | the difference as a list with accept/reject | S–M | none |
| M6 | IDX files | teams on Altium, Creo, Solid Edge | none | reader first, then changes | L | wait for KiCad's code; its licence (KiCad is GPL) would bind reuse in an MIT/Apache tool |
| M7 | **Reverse-engineering guide in the panel**: insert scan, align, section, fit, deviation report with a tolerance, "measured/assumed" per dimension | copying a broken bracket | every command exists, spread over ribbons | a guided path and a printable deviation report | S–M | none; breptile (MIT) is a possible second converter |
| M8 | **Make-ready check per process**: print (wall, overhang, insert holes), sheet (bend radius, hole to bend, flat size), milling (inner radius) with editable limits, then export 3MF/DXF/STEP plus drawing as one package | ordering parts | thickness, draft, sheet rules, slicer hand-over | overhang check not found; one report per process | M | limits from the chosen shop |
| M9 | Finish GD&T against ISO 1101 / ASME Y14.5 | production drawings | provisional symbols | checking against paid standards | M | buy the standards; until then print a warning |

- M1, M2 and M3 together answer the most common housing question. A box check can pass a design that hits a rib or a screw boss. [own]
- A scan's own noise is included in the deviation numbers; SolidCraft's page says the result is a comparison, not a conformity check. A report should repeat that.

### Gaps
- How much radiation adds in a sealed box was not quantified; the repository only says "Hot parts in still air read high" ([solidcraft-multiphysics.md](docs/tools/solidcraft-multiphysics.md)).
- Specific shop limits for printing and sheet metal were not collected.
- KiCad's IDX merge request was not opened; its state after February 2026 is unknown.

## RF/EMC: what turns the tab into a usable pre-compliance bench?

### Takeaway
The tab analyses files; it has no instrument input, no built-in limit lines and no cable estimate. Limit presets plus live tinySA/NanoVNA capture, and a common-mode cable current check joined to harness lengths, would give the most, because a few microamps on a cable are enough to fail.

### Cited Findings

**What exists**
- Patch seed, openEMS script, Touchstone S11 analysis with Smith chart, FFT with harmonic ladder, custom mask as JSON, stale-result marks, heuristic noise-source list [repo] — [RF_EMC_PERSPECTIVE.md](docs/RF_EMC_PERSPECTIVE.md)
- The parser reads N-port files, but the analysis uses only S11; S21 is not shown [repo] — [analysis.py](embeddyn/rf/analysis.py)
- No code for tinySA, NanoVNA, SCPI or VISA was found in `embeddyn/`; `hil/devices.py` holds only a protocol and a mock device [repo] — [devices.py](embeddyn/mechatronics/hil/devices.py)
- The cockpit says "Mask clear" from 3 dB margin upward [repo] — [studio.js, line 542](embeddyn/mechatronics/gui/static/studio.js)
- The noise-source list works on words in node names (pwm, clock, buck, usb, can …), not on edge times or currents [repo] — [studio.js, line 598](embeddyn/mechatronics/gui/static/studio.js)
- Mask values are compared with the RMS level of single FFT bins [repo] — [analysis.py](embeddyn/rf/analysis.py)

**Limits (primary: US rules)**
- Conducted, 50 µH/50 Ω LISN, other than Class A digital devices: 0.15–0.5 MHz 66 falling to 56 dBµV quasi-peak and 56 to 46 average; 0.5–5 MHz 56/46; 5–30 MHz 60/50. Class A: 79/66 and, above 0.5 MHz, 73/60 [page] — [47 CFR 15.107](https://www.law.cornell.edu/cfr/text/47/15.107)
- Radiated Class B at 3 m: 100 µV/m (30–88 MHz), 150 (88–216), 200 (216–960), 500 above. Class A at 10 m: 90, 150, 210, 300 [page] — [47 CFR 15.109](https://www.law.cornell.edu/cfr/text/47/15.109)
- In dBµV/m the Class B values are 40.0, 43.5, 46.0 and 54.0 [own conversion]
- The documentation's sample mask uses 56 dBµV up to 30 MHz. That is 4 dB stricter than 15.107 quasi-peak above 5 MHz, so it is not that limit line [repo and page] — [RF_EMC_PERSPECTIVE.md](docs/RF_EMC_PERSPECTIVE.md), [47 CFR 15.107](https://www.law.cornell.edu/cfr/text/47/15.107)

**Why products fail**
- About half fail (or pass) at the first attempt: Intertek reports about 50 % initial failures, Tektronix about 50 % passing without pre-compliance. General industry figures, second hand [page] — [Military Aerospace, August 2026](https://www.militaryaerospace.com/home/article/55401066/reducing-emc-qualification-risk-in-aerospace-and-defense-electronics)
- Nemko's ten causes (June 2026) include radiated and conducted emissions, layout and return paths, cable shields and their termination, grounding, supply noise, clock harmonics, enclosure openings and seams, and waiting until the final test. No percentages given [page] — [Nemko](https://www.nemko.com/blog/why-products-fail-emc-testing-the-10-most-common-causes)
- Common-mode cable current: 8 µA on a 1 m cable at 30 MHz reaches 100 µV/m at 3 m [search], and "6 to 8 µA" of harmonic current can fail Class B [search] — [In Compliance](https://incompliancemag.com/?p=34849), [In Compliance, current probes](https://incompliancemag.com/troubleshooting-with-rf-current-probes/)
- Short-cable formula E ≈ 1.257e-6 · f · L · I / r reproduces the 8 µA [own check; formula from general knowledge]. It holds only for cables short against the wavelength.
- Slide the current probe along the cable to find the maximum, since standing waves occur [search] — [Com-Power](https://www.com-power.com/uploads/technote/UsingtheCurrentProbe.pdf)
- Stitching capacitors at a plane split lowered **simulated** emissions by 5–10 dB. Net crossing a split, net changing reference plane and net near the plane edge are the three rules described [page; vendor, 2021] — [Semiconductor Engineering](https://semiengineering.com/pcb-design-rules-for-electromagnetic-compatibility/)
- TI: avoid crossing plane splits; ground stitching vias within 200 mil (5.1 mm) of a signal's layer change, closer is better [search] — [TI SPRAAR7J](https://www.ti.com/document-viewer/lit/html/SPRAAR7J/GUID-AD6D2D54-84AC-47F5-A2ED-87883A148A25)

**Cheap instruments**
- tinySA Basic: 100 kHz–350 MHz and 240–960 MHz inputs, RBW 3–600 kHz, ±2 dB after calibration, input maximum +10 dBm, USB serial control [page] — [tinySA wiki](https://www.tinysa.org/wiki/pmwiki.php?n=Main.Specification)
- tinySA Ultra: RBW 200 Hz to 850 kHz [search] — [Test & Measurement Tips](https://www.testandmeasurementtips.com/tinysa-ultra-a-low-cost-spectrum-analyzer-that-fits-in-your-pocket/); quasi-peak for scans added in firmware 1.4-187 [search] — [firmware changelog](https://qsl.net/g0ftd/other/TinySA-ULTRA/changelog.txt)
- `tsapython` controls Basic, Ultra and Ultra+; needs only pyserial; **GPL-2.0**; only the Ultra ZS405 was tested on hardware; 290 or 450 points per scan; unofficial [page] — [TinySA_Python](https://github.com/LC-Linkous/TinySA_Python)
- `nanovna-tools` saves S11/S21 of a NanoVNA-H as `.s1p`/`.s2p` and tinySA scans as CSV; `check_s11.py` flags |S11| > 1 as a calibration fault; licence is in its LICENSE file, not read [page] — [nanovna-tools](https://github.com/Ho-Ro/nanovna-tools)
- Pre-compliance practice: scan with peak first, quasi-peak only at suspicious frequencies; keep conducted emissions at least 10 dB under the limit [search] — [TekBox guide](https://cdn.shopify.com/s/files/1/0094/4878/3972/files/AN_spectrum_analyzers_for_EMC_testing.pdf), [Tektronix](https://www.tek.com/en/documents/application-note/low-cost-emi-pre-compliance-testing-using-spectrum-analyzer) (page refused the fetch; which guide gives the 10 dB was not established)

### Inferences

| # | Improvement | Task it speeds up | Today | Missing | Effort | Depends on / licence |
|---|---|---|---|---|---|---|
| R1 | **Limit library**: FCC 15.107/15.109 A and B with detector, distance, source and date; user entry for CISPR 32/11/25. Margin colours: red over, amber under 10 dB, green above | every noise review | hand-typed JSON; green at 3 dB | presets, quasi-peak and average as separate lines, unit dBµV/m | S | FCC text is public; CISPR tables are paid, take values from a bought copy |
| R2 | **Spectrum import and live capture**: CSV from any analyser first, then tinySA over USB, then SCPI | near-field hunting, LISN scans | FFT of waveforms only | frequency-domain input, max hold, RBW and detector stored, probe/LISN/cable correction table, before/after overlay, ambient subtraction as a view only | S (CSV), M (live) | pyserial BSD; write own small driver, as GPL-2.0 `tsapython` would bind the Lab; PyVISA for SCPI (licence to check). Output off by default |
| R3 | **NanoVNA live** S11/S21 with calibration note | antenna and filter tuning | Touchstone file upload | serial capture, \|S11\| > 1 warning, S21 plot | S–M | own driver |
| R4 | **Cable emission estimate**: common-mode current to field at 3/10 m, with cable length from RouteCore and limit from R1; accepts a clamp-probe reading with its transfer impedance | deciding choke, shield or shorter cable | none | formula, probe table, resonance warning when the cable nears a quarter wave | S | label as estimate |
| R5 | **Return-path check on the board**: nets crossing a plane gap, layer change without a nearby ground via, fast net at a plane edge, connector without ground nearby | layout review before ordering | Gerber/KiCad readers; heuristic by name | geometry check on `.kicad_pcb` copper and zones, net classes by edge time | L (M for the split rule alone) | KiCad import in Python; thresholds editable |
| R6 | **Filter and match designer**: L/Pi match from a measured impedance, LC and common-mode filter with real part parasitics, run in ngspice against a LISN model | conducted emissions, antenna match | single series reactance hint; ngspice in the Lab | synthesis, E-series parts, LISN circuit, damping check | M | scikit-rf optional (already an extra) |
| R7 | **Virtual LISN run**: supply in ngspice with a 50 µH/50 Ω LISN, spectrum with 9 kHz bandwidth, compared with R1 | converter design before the board exists | FFT of any channel; ngspice | LISN part, receiver-bandwidth resampling, peak/average; quasi-peak later | M | common-mode results need stray capacitances the user must give |
| R8 | **Noise-source list from data**: clock, edge time, current and loop from the project instead of node names; predicted harmonics listed next to measured peaks | finding who makes the 144 MHz peak | word match; harmonic numbers of one waveform | attributes, matching measured peaks to all known clocks | S–M | none |
| R9 | **EMC log**: each scan with photo, probe place, change made, margin; test plan and report | debug sessions, handing over to a test house | none | records and a printable report | M | none |
| R10 | Stack-up impedance (microstrip, stripline, coplanar) | controlled impedance | patch formula only | closed-form calculator with accuracy note | S | open formulas |

- Order: R1, R2 (CSV), R4 and R8 first; all are small and make the existing plot meaningful. [own]
- The tab must keep saying "pre-compliance": an FFT bin's RMS level is not a quasi-peak reading at 9 kHz bandwidth. [own; the existing page says the same in other words]

### Gaps
- CISPR 32 and CISPR 11 limit tables were not confirmed from the standards; no values are given here on purpose. The FCC rule lets makers use CISPR 22 limits instead — [47 CFR 15.109(g)](https://www.law.cornell.edu/cfr/text/47/15.109).
- tinySA Ultra's exact 9 kHz and 120 kHz settings and the accuracy of its quasi-peak detector: not confirmed.
- No measured (not simulated) figure for a trace crossing a split was found.
- Both In Compliance pages came back empty when opened; the µA figures rest on search extracts, but agree with the formula.

## Which checks between electronics, harness and mechanics find errors before a prototype is built?

### Takeaway
Each tab checks its own data well; almost nothing is checked across them. Seven cross-checks can be built mostly from data that is already there, and they belong in the existing design-rule list with its severities and waivers.

### Cited Findings
- The Lab's rule set covers connections, boards and collisions, has project rules and waivers, and sends the user to other tools for the rest: "Cables are checked on RouteCore's 3-D bench, and CAD assemblies with SolidCraft's interference check" [repo] — [design-rules.md](docs/guides/design-rules.md)
- RouteCore keeps its own rules with severity policy and waivers by fingerprint [repo] — [AUTOMATION.md](externals/route_core/docs/AUTOMATION.md)
- Zuken groups harness errors as wire on the wrong pin (often across two mating halves), parts that do not fit, and documents that drift apart [earlier report] — [Zuken blog](https://www.zuken.com/us/blog/common-pitfalls-of-wire-harness-design-and-how-to-avoid-them/)
- Connector-to-cutout error can reach 1.25 mm in a plain three-part chain [page] — [EE notebook](https://applied-ee.github.io/ee-notebook/docs/design-development/pcb-layout-and-physical-integration/mechanical-constraints)
- Cable shields, enclosure openings and return paths are on Nemko's list of failure causes, and all three cross tab borders [page] — [Nemko](https://www.nemko.com/blog/why-products-fail-emc-testing-the-10-most-common-causes)

### Inferences

| Check | Data from | Finds | State today | Effort |
|---|---|---|---|---|
| X1 Current, voltage and fuse of each wire against wire, contact and board connector | simulation, board file, RouteCore | thin wire, wrong fuse, overloaded pin | rules exist, no feed (H1) | S |
| X2 Pin by pin across each mated pair, incl. mirrored and swapped pins | board file, harness, second board | wrong pinout | missing (H7) | M |
| X3 Connector opening against housing cutout, with tolerance | board, SolidCraft | plug does not go in | missing (M2, M3) | M |
| X4 Board, parts and **cables** against the real housing; bend radius and plug room | board, RouteCore bench, SolidCraft | cable has no room, rib hits part | box only; cable bench separate (M1) | M |
| X5 Cable length: bench length against cut length and against bus limits | RouteCore, comms model | short cable, CAN too long | separate (H8) | S–M |
| X6 Heat: loss per part to housing temperature to wire and part derating | simulation, Multiphysics, RouteCore | overheating in the closed box | separate (M4) | M |
| X7 EMC: fast signal on a long or unshielded cable; shield without a bond; cable near a quarter wave at a clock harmonic | signals, harness, limits | radiating cable | missing (R4, R8) | M |
| X8 Revision match: board, harness and housing were made from the same project state | all | parts of different revisions ordered together | netlist kept beside the harness; no comparison found | S |

- Show all in **one findings list**, read from the three tools, each row opening the right tab. The links already exist for BOM lines ([lab.md](docs/reference/lab.md)). Before "order", show open errors **and** checks that had no data. [own]
- Suggested build order: H1/X1, R1, X8, R2 (CSV), H4, M3, then M1/M2 with X3/X4, then H2, M4, R5. The first six are S or S–M. [own]

### Gaps
- No study was found that says which cross-check prevents the most prototype rounds; the order is a judgement.
- How often the Lab's users have both a SolidCraft housing and a RouteCore harness for one project is unknown.
