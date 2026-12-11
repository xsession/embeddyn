# Harness design tools: manufacturing workflow and most useful features (small/mid-size teams, state of practice 2026)

Scope note: findings come from vendor documentation (Zuken, Komax, Cirris, CAMI/CableEye, PTC, Altium, RapidHarness, Splice CAD), trade press (Assembly Magazine), the WireViz GitHub issue tracker (queried through the public GitHub API on 2026-12-10), and user forums (HP Academy, KiCad forum, Hackaday comments). Vendor pages describe their own products and are marked as such. Paid standards (IPC/WHMA-A-620, USCAR) could not be read directly; numbers attributed to them are second-hand.

## 1. What documents does a harness shop need?

### Takeaway
The working set is: a 1:1 formboard (nailboard) drawing with fixtures, a wire list that doubles as the cut list (wire ID, spool/type, length, from connector/cavity, to connector/cavity), connection (pinout) tables per connector, a BOM that counts every small part (terminals, seals, looming, labels, splices), a label list, and a test program. A quote request needs at minimum drawing + BOM + quantities + labeling and test requirements; incomplete packages are a named cause of quoting delay.

### Cited Findings
- A formboard is a one-to-one drawing of the harness, enriched with manufacturing objects: "bundle forks, connector holders, clip holders or tape position indicators" are drawn on it — [Zuken E3.formboard](https://www.zuken.com/en/products/electrical-wire-harness-design/e3-series/products/formboard)
- E3.formboard separates "manufacturing length" from "display length" (drawing can be tidied/compressed while true cut lengths are kept); wire lengths are computed automatically and a packing algorithm computes the outside diameter of each harness segment — [Zuken wire harness documentation](https://www.zuken.com/en/product/e3series/wire-harness-documentation/)
- Connection tables list pin, wire, cable, signal, gauge, color and target, and update dynamically; documenting the wire color at each pin is called out as an assembly-efficiency aid — [Zuken wire harness documentation](https://www.zuken.com/en/product/e3series/wire-harness-documentation/)
- PTC Creo's harness manufacturing drawing: the wire list gives wire name, spool name, length, connector reference designator and cavity/pin number; "the wire lengths mentioned in the Wire List table should be used for manufacturing"; lengths are rounded to the nearest millimetre or 0.1 inch — [PTC Creo Harness Manufacturing Drawing](https://support.ptc.com/help/creo/creo_plus/usascii/electrical_design/harness_mfg_extn/Harness_Manufacturing_Drawing.html)
- Altium's harness manufacturing drawing contains a wiring list with start/end points and parameter values per wire, plus BOM — [Altium manufacturing drawing](https://www.altium.com/documentation/altium-designer/harness-design/manufacturing-drawing)
- Zuken's harness BOM tracks components, wires, cables, looming parts, labels, splices and miscellaneous parts — [Zuken Harness Builder](https://zuken.com/us/product/e3series/harness-builder/)
- RapidHarness (vendor claim) outputs: cut list (wire and cable cut lengths), BOM (also aggregated across a system), wiring/connection tables printable on their own pages, to-scale 1:1 formboards, a list of bundle labels to print, strip lengths for contacts/ferrules/terminals/splices, revision-history table — [RapidHarness](https://rapidharness.com/)
- For a quote, the buyer sends a drawing, a bill of materials and quantities; target dates, labeling needs and test requirements complete the request — [Xometry wire harness assembly](https://www.xometry.com/resources/machining/wire-harness-assembly/)
- RFQs issued without complete drawings, BOMs, connector details or specifications force suppliers to clarify basics before quoting — [I-Connect007 / Cableteque article](https://iconnect007.com/article/150172/cableteque-launches-cableteque-ai-for-wire-harness-manufacturers/150169/flex)
- Testers want the connectors themselves described: Cirris Easy-Wire has a "Connector Registry" where connectors (with imported or drawn pin graphics) and splices are registered before a test program can reference them; test-point "labels" replace raw point names in prompts, errors and reports; it produces a "Test Program Report" and an "Assembly Wiring Report" — [Cirris easy-wire manual CH2/CR 2015.3.0 (PDF mirror)](https://www.rbracing-rsr.com/downloads/wiring_pdfs/easywire_ch2_cr_2015.3.0.pdf)
- Cirris defines a splice as a wire junction "that do[es] not connect to a test point"; a wire to a splice is tested through the test points of the other wires on that splice — same [Cirris easy-wire manual](https://www.rbracing-rsr.com/downloads/wiring_pdfs/easywire_ch2_cr_2015.3.0.pdf)
- CableEye prints cable documentation (wire list, auto-drawn schematic, notes) to paper/PDF and prints labels automatically when a cable passes test — [CAMI Research CableEye software](https://www.camiresearch.com/cableeye_software.html)

### Inferences
- Minimum useful output pack for a small tool: (1) 1:1 formboard PDF/SVG tiled or roll-printable, with fixture/fork/tape marks and breakout dimensions; (2) cut list with wire ID, type/colour/gauge, cut length, strip length each end, terminal + seal each end, marking text; (3) from-to list; (4) per-connector pinout table with face view and cavity fill (wire / plug / empty); (5) BOM rolled up including terminals, seals, cavity plugs, covering lengths, labels, splices, heat-shrink; (6) label list; (7) test netlist. None of the sources lists these as one canonical set; the set is assembled from the vendor outputs above.
- The wire list is used three ways (cut, assemble, test), so one authoritative table with stable wire IDs matters more than drawing polish.
- Splices need to be first-class objects in every output, because testers model them explicitly as non-test-point nodes.

### Gaps
- No independent (non-vendor) checklist from a contract harness shop of the exact drawing content they require was retrieved; the Assembly Magazine article fetched covers design advice only.
- Covering (tape, braid, conduit, heat-shrink) length tables and splice detail sheets are listed in the question but no source giving their usual format was found; only BOM-level mention (Zuken "looming parts") and RapidHarness "covering fit checks".
- DIT-MCO and Adaptronic documentation was not found/fetched.

## 2. What do automatic cut-strip-crimp machines (Komax, Schleuniger) need as input?

### Takeaway
For Komax the documented route is: CAD exports a CSV wire/cut list, Komax TopConvert converts CSV into WPCS (Wire Processing Communication Standard), and TopWin-controlled machines load the resulting job and article data. The CAD export must already guarantee that every wire is connected, every wire type and every terminal exists on the machine, and lengths are within limits.

### Cited Findings
- TopConvert "translates CSV data into WPCS format (Wire Processing Communication Standard) to easily load entire cutting lists into wire processing machines" — [Komax TopConvert](https://www.komaxgroup.com/products/software-and-networking/topconvert)
- WPCS is "a flexible interface that enables the simple networking of fully automatic wire processing machines"; related Komax software: DLW (prepares production data for automated wire prefabrication down to batch size 1), QCenter (integrates crimp-height and pull-out-force measurement, releases production only when values match targets), MIKO (real-time exchange between machines and production planning/MES) — [Komax WPCS](https://www.komaxgroup.com/products/software-and-networking/wpcs)
- Zuken E3.ExportToKomax: exports wire list as .csv, imports into TopConvert, converts to WPCS. Before export it checks that all wires are connected and available on the machine, that all connector pin terminals are available on the machine, and that wire lengths are within upper/lower warning limits. Wires are grouped into one bundle per device (bundles can be split) and sequenced by X/Y/Z coordinates — [Zuken E3.ExportToKomax](https://zuken.com/en/product/e3series/e3-export-to-komax)
- WPCS is an optional TopWin interface through which job and article data are exchanged; feedback (material consumed, errors, job status) can be written back in simple ASCII — [Mikom software overview](https://www.mikomgroup.com/lang-en/software.php); search-result summary of [Komax TopWin WPCS PDF](https://komtech.co.za/wp-content/uploads/2020/07/0068407_0_PRO_TopWin_WPCS_EN.pdf) (the PDF itself returned HTTP 404 when fetched)
- TopWin can import cutting lists and orders from spreadsheets or from MES/ERP via standardised interfaces including WPCS — [TopWin listing](https://komax-topwin.software.informer.com/) (third-party software directory, low authority)
- Bentley Promis.e exports to Komax using a Komax formatting file, and the Komax import requires metric dimensions — [Bentley Promis.e help](https://docs.bentley.com/LiveContent/web/Promis.e%20Help-v11/en/GUID-BD9A2803-025C-4D03-B6C8-BD0F9203198A.html)
- Komax "Wire Mind" is a newer offering that imports and maps wire lists to digital twins — [Komax Wire Mind listing](https://www.environmental-expert.com/services/wire-mind-digital-services-1157407)

### Inferences
- A lightweight tool does not need to emit WPCS directly: a clean, configurable CSV cut list (metric, one row per wire: ID, wire part/type key, colour, cross-section, cut length, strip length A/B, terminal key A/B, seal key A/B, marking text, quantity, bundle/batch group) is the practical interchange because TopConvert and spreadsheet import accept it. Column names must be mappable, since machine-side keys are shop-specific.
- The pre-export checks Zuken runs (unconnected wires, unknown wire/terminal on the machine, length limits) are worth copying: they are what prevents a rejected job at the machine.
- Batch size 1 and bundle/sequence grouping (per device, by location) matter to shops that kit wires for panels and one-off machines.

### Gaps
- The record-level layout of WPCS could not be verified from a primary source (Komax's page gives no fields, the TopWin WPCS PDF link was dead). My unverified recollection is that WPCS data is exchanged as ASCII ".dds" files (article, job, wire, terminal, seal lists) — treat as unconfirmed; searches found no source for "DDS" in the Komax context.
- No Schleuniger (now Komax group) format documentation (e.g. CAYMAN / EASY ProductionServer import) was found.
- No source found for the CSV column set TopConvert expects.

## 3. How do testers (Cirris, CableEye, DIT-MCO, Adaptronic) take design data?

### Takeaway
Both mainstream bench testers can "learn" a known-good sample, but both also accept a typed/pasted or text-imported wire list, and both need a connector/fixture mapping (which tester point is which connector pin) that is separate from the netlist. Guided-assembly modes (light the next cavity, test-as-you-build) reuse the same data.

### Cited Findings
- Cirris Easy-Wire: test programs can be exported and imported as text files; the manual says the text files "can be created by exporting existing tests with a text editor, or exporting from a spreadsheet". CR/CH2 testers use *.TXT programs; ".WIR" import applies to Easy-Touch only — [Cirris easy-wire manual, section 10.7](https://www.rbracing-rsr.com/downloads/wiring_pdfs/easywire_ch2_cr_2015.3.0.pdf)
- On import, Easy-Wire looks up each connector referenced in the text file by name in the importer's Connector Registry — [Cirris: sharing test programs](https://cirris.com/sharing-test-programs-using-easy-wire-export-import/)
- Cirris cautions that editing exported program text should be done with care/with support guidance — [Cirris: sharing test programs](https://cirris.com/sharing-test-programs-using-easy-wire-export-import/)
- Cirris factory defaults: LV insulation resistance 5.00 kOhm, default wire (connection) resistance 5.0 Ohm; a low-voltage test always precedes a high-voltage test — [Cirris easy-wire manual, Set Low Voltage](https://www.rbracing-rsr.com/downloads/wiring_pdfs/easywire_ch2_cr_2015.3.0.pdf)
- Cirris "Learn Attached Wiring Pattern": learn from a known-good cable, with an explicit warning to verify what was learned; "complex learn" also learns resistors/diodes — same manual, section 4.5.2
- Cirris build modes: Sequential/Random/Single-Pass Build tests guide an operator through assembling the harness, "Loose Wires" variants defer the shorts check until all instructions pass; Smart-Lights identify connectors/cavities; hipot settings can be set per net group; 4-wire instructions exist — same [Cirris manual](https://www.rbracing-rsr.com/downloads/wiring_pdfs/easywire_ch2_cr_2015.3.0.pdf)
- CableEye: wire list entered in a built-in netlist editor (resistors, diodes, capacitors with tolerances), or by click-drag in schematic view, or learned from a sample; schematic is auto-drawn; no CSV/Excel wire-list import is described on the product page (CSV is mentioned only for data logs) — [CAMI Research CableEye software](https://www.camiresearch.com/cableeye_software.html)
- CableEye add-ons: PinMap (fixture editor mapping test points to connector pins), Connector Designer (custom connector graphics), AutoBuild guided assembly (touch a wire, software speaks/highlights target pin; Light Director lights the target cavity; wrong-cavity warning; steps logged), macros/JavaScript, barcode input, API and LabVIEW — [CAMI Research CableEye software](https://www.camiresearch.com/cableeye_software.html)
- CableEye example thresholds shown: 10 Ohm low threshold, 5 Ohm user-set fail threshold in an example — [CAMI Research CableEye software](https://www.camiresearch.com/cableeye_software.html)
- Visual inspection alone is weak: about 2 % false positives and 23 % false negatives were cited, an argument for electrical test — [Assembly Magazine, Harness Design Dos and Don'ts](https://www.assemblymag.com/articles/92603-harness-design-dos-and-donts)

### Inferences
- The most portable export is a plain net-oriented or from-to text/CSV: `CONNECTOR-PIN, CONNECTOR-PIN` per wire, with splices as named internal nodes, using exactly the connector reference names the shop registers on the tester. A per-tester syntax generator can be layered on later.
- Exporting expected resistance per wire (from length and gauge) would let shops set meaningful thresholds instead of the 5 Ohm default, but no source confirmed shops do this.
- The connector face view with cavity numbering that the design tool draws is the same artefact testers need for guided assembly, so a consistent view convention (mating face vs wire-entry face) must be stated on every pinout.

### Gaps
- The exact Easy-Wire text syntax was not extracted (the manual defers to its Help System); CableEye's import capability beyond the built-in editor is unconfirmed.
- No documentation found for DIT-MCO or Adaptronic (e.g. Adaptronic NT Control/wire-list import) formats.

## 4. Which design-time checks prevent the most common harness errors?

### Takeaway
The best-evidenced error classes are: wire on the wrong pin (often across two mating harnesses), a part that does not fit (wire gauge vs terminal, plating, backshell vs bundle diameter, seal bore vs wire OD, missing cavity plug), wires cut too short, and documents that drift apart after a change. Electrical checks (voltage drop, conductor sizing) are named as a failure cause, but without rule numbers in the sources found.

### Cited Findings
- Zuken's three pitfalls: (1) wire-to-pin connection errors, connections often spanning multiple harnesses; (2) wrong component selection: wire gauge that does not fit the connector pin, wrong terminal plating (tin vs gold), backshell that does not accommodate the bundle diameter; (3) failing to track changes: changing one harness but not its mate, updating the schematic but not manufacturing documents, moving a component in MCAD without adjusting harness length. Remedy named: data-rich parts library plus built-in design rule checks — [Zuken blog: common pitfalls](https://www.zuken.com/us/blog/common-pitfalls-of-wire-harness-design-and-how-to-avoid-them/)
- "Don't cut wires too short" is called one of the worst mistakes because it tends to scrap the whole harness; advice: "Estimate long, then route and cut or terminate to suit the need" — [Assembly Magazine](https://www.assemblymag.com/articles/92603-harness-design-dos-and-donts)
- Relying on Visio drawings plus Excel connectivity lists "invites human errors and unscheduled rework"; do not base lengths on handwritten measurements from prototypes; route in 3D with true wire/bundle diameters and flagged bend-radius violations; do not bundle high-speed and power signals without protection — [Assembly Magazine](https://www.assemblymag.com/articles/92603-harness-design-dos-and-donts)
- Sealing failure modes listed by a harness maker: wire seal bypass, wire OD undersized for the seal bore, incomplete seal seating, seal distortion from wrong insertion tool/force — [Season Group](https://www.seasongroup.com/?p=4928) (vendor blog, via search summary)
- Cavity plugs seal a single cavity where no contact is installed, in male or female housings — [TE cavity plug e-card](https://te.com/content/dam/te-com/documents/automotive/global/aut-Ecard-SWS-Cavity-Plug-en-0524-final.pdf)
- Incorrect conductor sizing and excessive length cause voltage drop and heat; miscalculated lengths and routing conflicts cause shop-floor rework; recalls cited for harness routed too close to a driveshaft (400+ EVs), vibration damage, and a Saab 2000 wiring mix-up — [Altium: wire harness failures](https://resources.altium.com/p/wire-harness-failures) (vendor article; no rule numbers given)
- Checks actually shipped in small tools: EZ Wire real-time checks for duplicate pins, wire colour conflicts and connection mistakes — [HP Academy blog](https://www.hpacademy.com/blog/wiring-diagramschematicdocumentation-software/); RapidHarness "Rule Checker" that jumps to the offending item, bundle inspection per segment, covering fit checks against calculated bundle diameter, and "Design Configurations" that auto-add related parts (contacts, seals, backshells, tools) — [RapidHarness](https://rapidharness.com/)
- Zuken's pre-machine checks: all wires connected, wire and terminal available on machine, lengths within warning limits — [Zuken E3.ExportToKomax](https://zuken.com/en/product/e3series/e3-export-to-komax)
- Length tolerances attributed to IPC/WHMA-A-620 by a cable maker (plus-only): up to 1 ft +1 in/-0; >1 to 5 ft +2 in/-0; >5 to 10 ft +4 in/-0; >10 to 25 ft +6 in/-0; >25 ft +5 %/-0 — [Epec blog](https://blog.epectec.com/ensuring-cable-assemblies-meet-ipc-whma-a-620-and-beyond). A different secondary source gives symmetric "typical" values (up to 12 in ±0.25 in; 12 to 36 in ±0.5 in; 36 to 120 in ±1 in; over 120 in ±2 %) — search summary of [NextPCB](https://www.nextpcb.com/blog/ipc-whma-a-620-standard) / [Hooha](https://www.hoohawirecable.com/news/en/what-is-ipc-whma-a-620.html). The two conflict; neither quotes the clause.
- Bend radius: secondary sources say "often no less than 3 times" and "often no less than 6 times" cable diameter; a 10x figure was not confirmed — search summaries of [NextPCB](https://www.nextpcb.com/blog/ipc-whma-a-620-standard) and [Hooha](https://www.hoohawirecable.com/news/en/what-is-ipc-whma-a-620.html). IPC/WHMA-A-620 revision F is dated October 2025 per the IPC table of contents — [IPC-WHMA-A-620F TOC](https://www.electronics.org/TOC/IPC-WHMA-A-620F-TOC.pdf)
- A user comment on Splice CAD asked specifically for pin-to-wire-size checks and crimp tool information — [Hackaday comments](https://hackaday.com/2025/07/07/splice-cad-cable-harness-design-tool)

### Inferences
- Rank of checks by evidence and cost of the error they prevent: (1) connectivity consistency across mating connectors (pin swap / mis-mate, same signal on both halves); (2) terminal accepts wire cross-section AND insulation OD, seal accepts insulation OD; (3) every cavity of a sealed housing has either a terminal+seal or a plug, and the BOM counts them; (4) duplicate wire IDs / duplicate pin use / unconnected wire ends; (5) length sanity: no zero/negative, within min/max, plus-only tolerance by default because short wires scrap the harness; (6) bundle diameter vs covering, backshell, grommet, conduit; (7) bend radius at breakouts as a multiple of bundle OD with the multiple user-set (sources disagree: 3x to 6x quoted); (8) voltage drop and ampacity per circuit; (9) signal segregation (power vs high-speed).
- "Auto-add accessories" (choose housing, get terminals/seals/plugs/backshell/tool suggested) prevents the missing-small-part class of error more cheaply than a check that fires afterwards.

### Gaps
- Splice balance rules (cross-section ratio between the two sides, max wires per splice, centre vs end splice) were searched and not found in an open source; they are likely in SAE/USCAR-45 and OEM workmanship specs, which are paid/unavailable.
- No sourced numeric rules for ampacity derating in bundles or voltage-drop limits (commonly quoted percentages are not cited here because no source was retrieved).
- No quantified ranking of error frequency from a harness shop was found; several vendor-blog statistics (e.g. crimp failure shares) were unsourced and are excluded.
- Bundle diameter formula (packing factor) not sourced; Zuken only says "a packing algorithm".

## 5. What do users of lightweight tools ask for and praise?

### Takeaway
WireViz users most want twisted pairs, end labels, jumpers/loops, splices (wire-to-wire), shared part libraries via includes, sheathing/heat-shrink, connector pinout face diagrams, per-wire gauge and length, mating-part links, a title-block PDF, and generators from CSV/KiCad. Users of GUI tools praise auto-drawn schematics, built-in error checks and ready libraries, and complain about price, missing metric sizes, weak splice support and closed file formats.

### Cited Findings
- WireViz open issues ranked by thumbs-up (GitHub API, 2026-12-10): #3 "Ability to specify twisted wires" (33 up-votes, 23 comments, open since 2020-06); #222 "Add labels on cable ends" (5); #270 "Need the ability to go from connector to wire to wire to connector" (3; splices); #350 "Way to implement Jumpers/Interconnects" (3 up-votes, 34 comments); #325 grouping connectors to represent e.g. a PCB with several connectors (3); #220 import external YAML files for shared connector/cable definitions (29 comments); #14 linked part numbers for mating connectors and contacts; #488 "WireViz Generator – Automating YAML creation from CSV, SQL, and KiCad" (opened 2025-12-12) — [WireViz issues](https://github.com/wireviz/WireViz/issues)
- Most-discussed WireViz issues: #286 "Ability to Specify Jumpers" (52 comments); #31 heat-shrink/sheathing information (22); #27 "Include connector pinout diagrams" (21; open question in the issue: "From which side of connector? Cable side or mating side?"); #268 different gauges and different lengths per connection (15); #282 "mm² to AWG tables are inaccurate" (15); #32 export technical drawing to PDF with frame, title block, BOM (12); #7 inches and other units (13); #316 "[meta] Project maintainer wanted" (25) — [WireViz issues](https://github.com/wireviz/WireViz/issues)
- #268 text: per-connection lengths need "some indication of a center from which to indicate lengths in both directions", i.e. WireViz has one length per cable and no topology — [WireViz #268](https://github.com/wireviz/WireViz/issues/268)
- #220 motivation: a company-wide shared "library" of connectors — [WireViz #220](https://github.com/wireviz/WireViz/issues/220)
- WireViz maintenance is thin: a "Project maintainer wanted" meta-issue is open — [WireViz #316](https://github.com/wireviz/WireViz/issues/316)
- Splice CAD (browser-based, node editor, parts pulled by part number, SVG/PDF/CSV-BOM export, share links, version control). Commenters asked for: KiCad/PCB integration, an open human-readable file format like WireViz, WireViz YAML import/export, metric mm² sizes (AWG-only search was confusing), stripe/band colours, designing before real parts are chosen (generic parts), note tables/callouts for tie-wraps and sheaths, fuses, multiple wires per pin/splices, mate-side views and readable pin numbers, pin-to-wire-size checks, crimp tooling. One experienced builder called it too complicated for shop-floor use; one professional said it covers about 80 % of needs — [Hackaday article and comments](https://hackaday.com/2025/07/07/splice-cad-cable-harness-design-tool)
- Splice CAD vendor page (2026): built-in parts database (JST, Molex, Samtec, Tensility, TE), auto BOM, SVG/PNG/PDF export, Python library (splice-py), embeddable viewer, MCP server for AI agents, free desktop app; KiCad PCB/schematic/netlist import and improved WireViz YAML import appear in its Dec 2025 update notes — [Splice CAD](https://splice-cad.com/), [Splice updates Dec 22 2025](https://splice-marketing-6kg.pages.dev/blog/splice-updates-december-22-2025)
- HP Academy (motorsport) tool roundup: harness.design free tier then USD 29 subscription, praised as visual and quick to learn; EZ Wire USD 29/month DIY and USD 129/month commercial, praised for real-time error checks, 1,350+ connector designs and 60+ ECU/PDM/sensor configurations; RapidHarness free tier limited to 5 designs and 30 connections per harness, Standard USD 219/month, Professional USD 299/month, "the next step up from Visio" but "more of a leap" and expensive; Visio/draw.io/Lucidchart criticised for no wiring library; spreadsheets praised for connector pinouts — [HP Academy blog](https://www.hpacademy.com/blog/wiring-diagramschematicdocumentation-software/)
- Forum opinions: users happy with RapidHarness; one found the demo good but could not justify cost for low volume; Arcadia Harness Express seen as more complete at similar price — [HP Academy forum](https://www.hpacademy.com/forum/professional-motorsport-wiring-harness-construction/show/harness-design-software), [HP Academy forum, Arcadia thread](https://www.hpacademy.com/forum/efi-wiring-fundamentals/show/anyone-use-cadonix-arcadia-harness-express/)
- KiCad: a control-panel designer asked for wire identifiers on each wire run with point-to-point connections; replies: KiCad nets are sets of connected nodes with no point-to-point topology, "not well suited", use EPLAN or scripts/net ties — [KiCad forum](https://forum.kicad.info/t/request-ability-to-generate-a-wirelist-from-within-kicad-eeschema/51136)

### Inferences
- The recurring wishes map to a short list: twisted pairs/shields as first-class, splices and jumpers, end labels, covering, face-view pinouts with a stated viewing side, shared library files, metric and AWG both, text/open file format, title-block PDF, and import from CSV/KiCad.
- Price sensitivity is strong below the professional tier (USD 29/month is accepted; USD 219+/month is "expensive" for occasional users), so a free/open tool with manufacturing outputs fills a real gap.
- "Too complicated for shop-floor use" suggests separating the engineer's editor from simple read-only shop outputs.

### Gaps
- No Reddit threads were retrieved (search did not surface them); QElectroTech user feedback was not researched; harness.design's own site returned only a title, so its feature list is from the HP Academy description only.
- GitHub thumbs-up counts are small (WireViz has few voters), so ranking beyond the top item is weak evidence.

## 6. How are length, service loops, tolerances, variants and revisions handled?

### Takeaway
Tools that produce trustworthy cut lists compute each wire's length from a harness topology (segments and breakouts on a layout or formboard) plus per-end additions (connector insertion depth, backshell entry, strip length, extra/loop length), not from one point-to-point number. Tolerances are length-banded and, in at least one cited table, plus-only. Revisions are handled by immutable versions and by keeping schematic, layout and manufacturing documents synchronised.

### Cited Findings
- RapidHarness (vendor): every connection length is built from the harness drawing and the parts on each end; lengths include connector insertion depth and backshell entry length; strip lengths for contacts, ferrules, terminals and splices; an "extra length" per connection and a default loopback length; inputs can be overridden individually or in bulk; bundle inspection shows which wires run through each section — [RapidHarness](https://rapidharness.com/)
- Zuken E3.formboard: wire lengths determined automatically from the formboard; manufacturing length kept separately from display length; segment outside diameter from a packing algorithm; IPC/WHMA-A-620 length tolerancing can be applied on a sliding scale by routed length — [Zuken wire harness documentation](https://www.zuken.com/en/product/e3series/wire-harness-documentation/)
- Wire-list lengths are rounded to the nearest mm or 0.1 in in Creo's manufacturing drawing — [PTC Creo](https://support.ptc.com/help/creo/creo_plus/usascii/electrical_design/harness_mfg_extn/Harness_Manufacturing_Drawing.html)
- Length-banded plus-only tolerance table (+1 in up to 1 ft … +5 % over 25 ft, minus zero) — [Epec blog](https://blog.epectec.com/ensuring-cable-assemblies-meet-ipc-whma-a-620-and-beyond); conflicting symmetric values in other secondary sources (see section 4)
- Practice advice: estimate long, terminate one end, cut/terminate the other on site — [Assembly Magazine](https://www.assemblymag.com/articles/92603-harness-design-dos-and-donts)
- Service loops in motorsport harnesses serve future re-pinning/repair; builders make reference jigs for consistent loop length — [HP Academy: service loops](https://www.hpacademy.com/technical-articles/are-service-loops-important-in-car-wiring/)
- Onshape users ask for the length of each wire segment between splices and connectors so a harness can be made elsewhere, and for bundle length/placement — [Onshape forum](https://forum.onshape.com/discussion/24479/how-to-measure-wire-lengths-to-a-splice)
- WireViz has a single length per cable; per-connection lengths are an open request — [WireViz #268](https://github.com/wireviz/WireViz/issues/268)
- Revisions: RapidHarness offers immutable versions, clones, full history with read-only past designs, revision table on the drawing, "where used" for parts, approved alternate part numbers — [RapidHarness](https://rapidharness.com/); Splice CAD has version control and read-only share links — [Hackaday](https://hackaday.com/2025/07/07/splice-cad-cable-harness-design-tool)
- Change-tracking failures named: mate not updated, manufacturing documents not regenerated, MCAD move without length update — [Zuken blog](https://www.zuken.com/us/blog/common-pitfalls-of-wire-harness-design-and-how-to-avoid-them/)
- Variants: RapidHarness's page lists no product-variant feature; "Design Configurations" there means related-part sets — [RapidHarness](https://rapidharness.com/). KBL/VEC (automotive) are the formats that model harness structure with part lists, connectivity and topology — [prostep KBL](https://ecad-wiki.prostep.org/specifications/kbl/v24/)

### Inferences
- Recommended length model: wire length = sum of topology segment lengths along its path + per-end adders (cavity/insertion depth, backshell, strip, service loop) + global or per-wire allowance, then rounded up to a shop increment; display tolerance by length band with a plus-only default.
- Because all generated documents derive from one model, "regenerate everything and diff" (cut list diff, BOM diff, pin changes) is the cheap way to address the change-tracking pitfall; a revision table on the drawing is expected.
- Variants/options (150 % harness with option codes) are an enterprise/automotive feature; for small teams, clone-and-diff plus optional branches flagged in the BOM is likely enough. This is a judgement, not sourced.

### Gaps
- No source describing how small tools implement variants/option codes; no primary A-620 text for tolerances; no sourced typical service-loop lengths.

## 7. Which integrations matter?

### Takeaway
For small teams the integrations with evidence of demand are: spreadsheet/CSV import and export (from-to lists, pin lists, BOM), KiCad/PCB netlist import to define connector pinouts, WireViz YAML or another open text format, PDF/SVG output, a 3D from-to exchange with MCAD for lengths, and CSV for cut machines. KBL/VEC are the automotive OEM exchange formats and are heavier than most small shops need.

### Cited Findings
- RapidHarness imports wire lists/from-to lists from Excel and device pin lists from ICD spreadsheets; exports PDF and Excel; names no third-party integrations — [RapidHarness](https://rapidharness.com/)
- MCAD tools take a from-to list as CSV: Autodesk Inventor imports a CSV wire list with a .cfg mapping file (each row gives a wire's endpoints such as U4 pin 2 to J12 pin 11) — [Autodesk Inventor help](https://help.autodesk.com/cloudhelp/2014/ENU/Inventor/files/GUID-30B323C1-2032-4469-AD2A-6E1C3DC3706A.htm); SolidWorks Routing imports a From-To list — [SolidWorks help](https://help.solidworks.com/2024/English/SolidWorks/sldpiping/t_importing_FromTo_list.htm); an Onshape wiring custom feature imports a from-to CSV made in a spreadsheet or exported from schematic software — [Onshape forum](https://forum.onshape.com/discussion/18756/custom-feature-cable-wire-routing/p1)
- Zuken syncs schematic, 3D model and manufacturing drawings and imports mechanical changes via a routing bridge — [Zuken blog](https://www.zuken.com/us/blog/common-pitfalls-of-wire-harness-design-and-how-to-avoid-them/); Altium offers ECAD-MCAD harness co-design — [Altium CoDesigner](https://altium.com/documentation/altium-codesigner/ecad-mcad-harness-codesign)
- KiCad integration is requested by users (harness as part of the schematic flow; generate mating connectors and signals from the PCB design) — [Hackaday comments](https://hackaday.com/2025/07/07/splice-cad-cable-harness-design-tool); Splice CAD reports importing KiCad PCB, schematic and netlist files and recommends including the .net file for pin signal names — [Splice updates Dec 2025](https://splice-marketing-6kg.pages.dev/blog/splice-updates-december-22-2025); a WireViz generator from CSV/SQL/KiCad was proposed in Dec 2025 — [WireViz #488](https://github.com/wireviz/WireViz/issues/488)
- An InvenTree plugin for WireViz exists (inventory/BOM integration) — [inventree-wireviz](https://github.com/inventree/inventree-wireviz)
- KBL (VDA 4964, "Kabelbaumliste") is an XML description of one harness: components such as connectors and wires, part lists, connectivity lists and topology; schema 2.4/2.5 — [VW/VOBES KBL document](https://ecad.prostep.org/specifications/kbl/dok_vobes-kbl-format_20190329.pdf), [prostep KBL 2.4](https://ecad-wiki.prostep.org/specifications/kbl/v24/). VEC (VDA 4968) is the broader, more modular model for the complete electrical system with an XML schema; a KBL-to-VEC converter reference implementation exists — [prostep VEC guidelines](https://ecad-wiki.prostep.org/specifications/vec/guidelines/)
- Komax MIKO connects machines to MES/production planning; TopWin accepts spreadsheet or MES/ERP imports — [Komax WPCS](https://www.komaxgroup.com/products/software-and-networking/wpcs)

### Inferences
- Priority order for a small-team tool: CSV/XLSX in and out (everything) > KiCad netlist/connector import > PDF/SVG at 1:1 > open text project format (diffable in git; WireViz YAML import/export as a bridge) > from-to CSV for MCAD routing and length read-back > machine CSV (Komax TopConvert) and tester text > KBL export (only if automotive customers ask) > VEC.
- A STEP-based 3D router is expensive to build; reading segment lengths back from MCAD (CSV) gives most of the value.

### Gaps
- No evidence found on how often small shops actually receive KBL/VEC; no source on ERP formats beyond generic CSV/Excel.

## 8. Ranked list of useful software features (derived)

### Takeaway
The features with the strongest practical payoff are those that make one harness model emit every shop document consistently (cut list with per-end terminal/seal/strip, 1:1 formboard, pinout face views, complete BOM), compute lengths from topology, and catch fit/connectivity errors before build; integrations and 3D come after.

### Cited Findings
- Each ranked item below rests on the findings in sections 1 to 7; the key supporting sources are repeated per item.
- 1. Single source of truth generating all documents, regenerated on every change (prevents "schematic updated, manufacturing documents not") — [Zuken blog](https://www.zuken.com/us/blog/common-pitfalls-of-wire-harness-design-and-how-to-avoid-them/), [Assembly Magazine](https://www.assemblymag.com/articles/92603-harness-design-dos-and-donts)
- 2. Topology-based lengths with per-end adders, overrides, plus-biased tolerance (short wires scrap the harness) — [RapidHarness](https://rapidharness.com/), [Assembly Magazine](https://www.assemblymag.com/articles/92603-harness-design-dos-and-donts), [Epec](https://blog.epectec.com/ensuring-cable-assemblies-meet-ipc-whma-a-620-and-beyond)
- 3. Cut list / wire list with wire ID, type, length, strip, terminal, seal, marking per end, exportable as mappable CSV (machine route is CSV to TopConvert to WPCS) — [PTC Creo](https://support.ptc.com/help/creo/creo_plus/usascii/electrical_design/harness_mfg_extn/Harness_Manufacturing_Drawing.html), [Komax TopConvert](https://www.komaxgroup.com/products/software-and-networking/topconvert), [Zuken E3.ExportToKomax](https://zuken.com/en/product/e3series/e3-export-to-komax)
- 4. Complete BOM including terminals, seals, plugs, coverings, labels, splices, with auto-added accessories per connector — [Zuken Harness Builder](https://zuken.com/us/product/e3series/harness-builder/), [RapidHarness](https://rapidharness.com/), [WireViz #14](https://github.com/wireviz/WireViz/issues/14)
- 5. Rule checker: mating-pin consistency, duplicate pins/IDs, terminal and seal vs wire size, unplugged sealed cavities, covering/backshell vs bundle diameter, length limits, jumping to the offending item — [Zuken blog](https://www.zuken.com/us/blog/common-pitfalls-of-wire-harness-design-and-how-to-avoid-them/), [RapidHarness](https://rapidharness.com/), [HP Academy blog (EZ Wire)](https://www.hpacademy.com/blog/wiring-diagramschematicdocumentation-software/), [Hackaday comments](https://hackaday.com/2025/07/07/splice-cad-cable-harness-design-tool)
- 6. 1:1 formboard with fixtures, breakout dimensions, compressed display vs true length — [Zuken E3.formboard](https://www.zuken.com/en/products/electrical-wire-harness-design/e3-series/products/formboard)
- 7. Connector pinout tables with face view, stated viewing side, wire colour per cavity — [WireViz #27](https://github.com/wireviz/WireViz/issues/27), [Zuken documentation](https://www.zuken.com/en/product/e3series/wire-harness-documentation/), [Cirris manual](https://www.rbracing-rsr.com/downloads/wiring_pdfs/easywire_ch2_cr_2015.3.0.pdf)
- 8. Splices, jumpers, twisted pairs, shields as first-class objects — [WireViz #3, #270, #286, #350](https://github.com/wireviz/WireViz/issues), [Cirris manual](https://www.rbracing-rsr.com/downloads/wiring_pdfs/easywire_ch2_cr_2015.3.0.pdf)
- 9. Shared, reusable parts library (company library files, generic placeholders, alternates, metric and AWG) — [WireViz #220](https://github.com/wireviz/WireViz/issues/220), [RapidHarness](https://rapidharness.com/), [Hackaday comments](https://hackaday.com/2025/07/07/splice-cad-cable-harness-design-tool)
- 10. Labels and coverings: end labels, bundle labels list, heat-shrink/sheath with lengths — [WireViz #222, #31](https://github.com/wireviz/WireViz/issues), [RapidHarness](https://rapidharness.com/)
- 11. Test export: from-to/net text for testers, splices as internal nodes, connector names matching the tester registry — [Cirris manual](https://www.rbracing-rsr.com/downloads/wiring_pdfs/easywire_ch2_cr_2015.3.0.pdf), [CableEye](https://www.camiresearch.com/cableeye_software.html)
- 12. Revision control: immutable versions, revision table, diff — [RapidHarness](https://rapidharness.com/)
- 13. Imports: spreadsheet from-to/pin lists, KiCad netlist, WireViz YAML; open text file format — [RapidHarness](https://rapidharness.com/), [Hackaday comments](https://hackaday.com/2025/07/07/splice-cad-cable-harness-design-tool), [WireViz #488](https://github.com/wireviz/WireViz/issues/488)
- 14. Electrical checks: voltage drop and conductor sizing per circuit — [Altium](https://resources.altium.com/p/wire-harness-failures)
- 15. MCAD exchange (from-to CSV out, lengths back), then KBL/VEC — [Autodesk Inventor help](https://help.autodesk.com/cloudhelp/2014/ENU/Inventor/files/GUID-30B323C1-2032-4469-AD2A-6E1C3DC3706A.htm), [prostep KBL](https://ecad-wiki.prostep.org/specifications/kbl/v24/)

### Inferences
- The ordering is my synthesis: items 1 to 5 address the errors that sources describe as scrapping harnesses or causing rework (short wires, wrong pin, wrong/missing small parts, stale documents); 6 to 11 are what the shop floor physically consumes; 12 to 15 scale the process. No source provides this ranking directly.
- Guided assembly (light the cavity / test-as-you-build) lives in the tester, so the design tool only needs to feed it clean pinout and netlist data.
- A free or low-cost tool that delivers items 1 to 7 sits in the gap between WireViz (diagram + BOM, single length per cable, thin maintenance) and RapidHarness-class tools at USD 219 to 299 per month.

### Gaps
- No survey or quantitative study of feature usage by small harness teams was found; the ranking is evidence-informed judgement.
- Not researched or not found: DIT-MCO, Adaptronic, Schleuniger formats, QElectroTech feedback, Reddit threads, harness.design feature details, USCAR splice rules, A-620 primary text.
