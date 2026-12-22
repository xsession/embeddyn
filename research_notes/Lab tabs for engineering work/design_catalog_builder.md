# Design, Catalog and Builder tabs: what would make them more useful for engineering work

Date: 2026-12-22. Code read at commit 72097aa9. No tool was run: statements about embeddyn come from reading code and docs, statements about other tools from their pages. "[inference]" marks my own judgement. Effort: S = days, M = 1 to 3 weeks, L = more than a month for one developer; these are rough judgements, not measured.

Builds on the two earlier reports in `reports/` ("Crumb and Velxio prototyping comparison", "Arduino boards sensors actuators emulation"); their findings are not repeated.

**Shortest summary**

1. Biggest gap: the three tabs describe *simulation* parts; none of them carries an *orderable* part. The Catalog shows no MPN, datasheet, lifecycle, stock or price column, and parts of an ngspice circuit do not get into the BOM.
2. Second gap: vendor SPICE models. The engine can already load them, but there is no import, pin-mapping and test route in the GUI, and the Builder cannot make a SPICE part.
3. Third gap: powerful engines exist only on the command line (tolerance, estimation, tuning, golden verification, requirements and evidence report, import of a KiCad project folder with its firmware). Bringing them into the tabs is cheaper than writing new ones.
4. KiCad should stay the PCB and manufacturing tool. embeddyn gains most by importing KiCad projects well and calling `kicad-cli` for checks and fabrication files, not by writing its own ODB++ or IPC-2581.

## 1. Which features make schematic and simulation tools effective in practice, and which does Design lack?

### Takeaway
Design already has analyses, Monte Carlo and worst-case corners, reusable groups and a waivable rule check. It lacks electrical pin-type checks, firmware-aware review checks, assembly variants, a readable difference between two versions, and GUI access to the verification tools it already has.

### Cited Findings

**What embeddyn has already (do not propose again)**
- Circuit analyses: transient, AC, DC sweep, noise, transfer, operating point; `.step`, `.meas`, `.four`, FFT, cursors, expressions; Monte Carlo and worst-case corners (up to 10 parts); LTspice `.asc` reading — `docs/guides/circuit-analysis.md`, `embeddyn/mechatronics/importer/spice_lab.py`, `gui/spiceview.py`, `importer/ltspice.py`
- System-level Monte Carlo with yield and Sobol sensitivity, only as CLI `mechatronics tolerance` — `embeddyn/mechatronics/tolerance.py`, `cli.py`. The roadmap lists "compare several runs", "edit binding files" and "tuning/tolerance jobs from the GUI" as open — `docs/project/roadmap.md` (Phase R5)
- Golden waveforms, energy balance, convergence and scenario matrices, CLI `mechatronics verify` — `embeddyn/mechatronics/verification.py`. A text search of the GUI server and scripts found no use of them.
- Requirements check and Markdown evidence report, CLI only — `cli.py` (`requirements-verify`, `evidence-report`), `embeddyn/mechatronics/digital_twin/traceability.py`
- Design rule check with severities, reasoned waivers, project rules, JSON output and an exit code for CI — `embeddyn/mechatronics/drc/`, `docs/guides/design-rules.md`, CLI `mechatronics drc`. Rules cover drivers, unconnected pins, units, ranges, logic levels, I2C address clashes, pin conflicts and collisions. A search of `drc/` found nothing on pull-ups, decoupling or test points.
- Groups reused as instances (an edit of one copy goes to all) — `gui/groups.py`, `gui/static/groups.js`, `docs/reference/lab.md`. Private libraries (git folder with boards, parts, designs) — `embeddyn/mechatronics/libraries.py`

**State of the suggestions in the earlier Crumb/Velxio report, checked in the code**

| Suggestion | State now | Evidence |
|---|---|---|
| Wokwi import and export | built (boards, LEDs, buttons; other parts are kept but not simulated) | `gui/wokwi.py`, `docs/reference/lab.md` "Wokwi projects" |
| Part failure, voltage/current/logic overlays | built on the 3-D breadboard | `docs/guides/breadboard.md`, `gui/livecircuit.py` |
| MCP server for agents | partly: an MCU-emulation server (SFR maps, Renode runs, builds); no tools for Lab schematics, circuits or BOM | `embeddyn/agents/mcu_emu/tools.py` |
| Headless scenarios for CI | partly: `mechatronics verify` with scenarios and golden traces; no serial-text expectations or JUnit output found | `verification.py` |
| In-app sketch edit and compile | not found (`arduino-cli` appears only in `devboards.py`) | text search |
| WASM custom chip API | not found | text search |
| Shareable links | not found; not investigated further | — |

**What other tools do**
- KiCad 10 (March 2026) added design variants: one schematic, different properties — [KiCad 10.0.0 release](https://www.kicad.org/blog/2026/03/Version-10.0.0-Released/)
- KiCad variants may differ in fitted status (DNP), any field except the reference, and exclusion from BOM, position files or simulation; "All variants share the same copper, the same netlist, and the same board outline" — [KiCad 10 schematic manual](https://docs.kicad.org/10.0/en/eeschema/eeschema.html)
- KiCad ERC works from pin types and a configurable conflict map: an input not driven and a power input without a power output are violations — [KiCad 10 schematic manual](https://docs.kicad.org/10.0/en/eeschema/eeschema.html)
- KiCad's simulator can tune R, L, C and DC sources, restrict values to E24/E48/E96/E192 and write the value back to the schematic — [KiCad 10 schematic manual](https://docs.kicad.org/10.0/en/eeschema/eeschema.html)
- Diff and merge with a GUI and a `git mergetool` option reached KiCad's *development* branch on 18 June 2026. It is a post-V10 feature, not in KiCad 10 — [KiCad forum, post-V10 news](https://forum.kicad.info/t/post-v10-new-features-and-development-news/66611)
- KiCad 10 extended design blocks from schematics to board layouts — [KiCad 10.0.0 release](https://www.kicad.org/blog/2026/03/Version-10.0.0-Released/)
- atopile (MIT) lets the designer write units, tolerances and assertions that the compiler checks, picks discrete parts parametrically, and runs checks in CI — [atopile repository](https://github.com/atopile/atopile)
- A firmware engineer's schematic review list: pin and peripheral/DMA/timer conflicts, pulls for lines that must be defined during MCU reset, duplicate I2C addresses, UART TX/RX and RTS/CTS crossing, debug header wiring, test points on rails and buses — [Interrupt blog](https://interrupt.nordicsemi.com/blog/schematic-review-checklist) (practitioner source; which items can be automated is my reading)
- A university checklist asks for review by someone outside the design, re-running ERC, and re-checking approved ERC errors since they can hide real problems — [Schematic checklist](https://embedded-systems-design.github.io/schematic-checklist) (seen as a search extract only)
- Worst-case practice: extreme value analysis is the most pessimistic and assumes constant sensitivities; Monte Carlo is the most realistic — [NASA Preferred Practice 1212](https://extapps.ksc.nasa.gov/Reliability/Documents/Preferred_Practices/1212.pdf) (search extract). The European handbook covers extreme value, root-sum-square and Monte Carlo — [ECSS-Q-HB-30-01A, 2011](https://ecss.nl/wp-content/uploads/handbooks/ecss-q-hb/ECSS-Q-HB-30-01A14January2011.doc) (older, search extract)

### Inferences

**Design tab: proposed improvements, in priority order**

| # | Improvement | Task it speeds up | embeddyn today | Missing | Effort | Depends on / licence |
|---|---|---|---|---|---|---|
| D1 | **Run comparison and "keep as reference"**: overlay two or more runs, one click to make a run the golden trace, pass/fail table of requirements | "Did my change break it?" at every iteration | golden, scenarios, requirements in the CLI; replay and CSV in the GUI | GUI page and run picker | M | none; roadmap R5 item |
| D2 | **Review rule pack** for the DRC: missing I2C pull-ups, UART TX to TX, reset/boot/chip-select pins floating during reset, peripheral or timer used twice, debug header, decoupling, power input without a source | review before ordering a board | rule engine, waivers, I2C address and pin-clash rules | pin electrical types and roles on board parts; about 8 rules | M | needs pin roles; boot pins need data per MCU |
| D3 | **Tolerance, tuning and estimation from the GUI**: right-click a parameter, set its tolerance, get yield, histogram and sensitivity ranking | choosing which parts need 1 % | `tolerance.py`, `tuning.py`, `estimation.py`; circuit-only Monte Carlo has a GUI | forms, job list, plots | M | none |
| D4 | **Project difference view**: added, removed and changed parts, wires, parameters and BOM lines between the open project and a file or git revision, drawn on the schematic; Markdown output for a review | review, "what changed since rev A" | project is YAML; undo only (40 steps, `gui/static/store.js`) | semantic diff and coloured overlay | M | git optional; layout-only changes must be filtered |
| D5 | **Assembly variants**: named sets of not-fitted parts, value and MPN overrides, firmware file; run and BOM per variant | prototype/production/regional builds | nothing found; scenarios override parameters for a test only | variant block in the project, selector, use in run, DRC and BOM | M | copy KiCad's rule (same netlist) so import stays possible |
| D6 | **Preferred values and write-back**: snap to E-series, sweep the neighbours, accept into the drawing | finishing a filter or divider | `.step`, tolerances, live run | snapping and accept button; not found in the code | S | none |
| D7 | **Assertions on the drawing**: "V(3v3) between 3.2 and 3.4 V", "Q1 below 60 % of rating", checked in every run and Monte Carlo sample | keeps the design intent with the design | `metrics:`, `limits:`, `requirements-verify` | one place to enter them in Design, stress ratio table against ratings | M | ratings must come from Catalog (C1) |
| D8 | **Review sheet**: one HTML/PDF with drawing, open findings, waivers with reasons, key plots, BOM, revision | design review and hand-off | evidence report in Markdown; pictures per plot | drawing export and assembly of the page | S to M | D1, D2 |

- D2 has the best ratio of value to cost: the rule engine exists and the checks catch faults that need a board respin.
- D3 and D1 are mostly GUI work over tested engines, so their risk is low.
- For worst case, the existing corners (2^n, limited to 10 parts) could be complemented by a sensitivity-based extreme value run (n+1 or 2n runs), which scales to large circuits. Effort S. It must warn when the response is not monotonic.

### Gaps
- No controlled study was found that measures how much ERC, variants or diffs save. Evidence is feature adoption and practitioner checklists.
- Altium, Flux, LTspice and tscircuit were not checked first-hand; no claim about them is made here.
- The complete KiCad ERC list was not read (the manual page was truncated).

## 2. How do engineers handle BOM, part lifecycle, alternates, sourcing APIs, IPC-2581/ODB++ and design for test?

### Takeaway
They tie an orderable part number to each schematic part, check lifecycle and second sources during design, and export fabrication data from the PCB tool. embeddyn has a BOM (inside Harness) but no part data that would make it decision-ready.

### Cited Findings

**What embeddyn has**
- One BOM per project with grouping, CSV, supplier fields and links back, kept in RouteCore and shown in the Harness workspace; the inspector links to it — `docs/reference/lab.md` "Real connectors, cables and the BOM", `embeddyn/mechatronics/partsbom.py`, `gui/static/inspector.js`
- `collect()` adds nodes with a `bom:` entry, dev boards, own boards with their parts, and display modules. Any other node is skipped, so the resistors and transistors of an ngspice circuit are not in the BOM — `embeddyn/mechatronics/partsbom.py` lines 134 to 172
- The manufacturer is guessed from the start of the part number — `partsbom.py` (`MAKERS`, `maker`)
- Catalog columns are kind, model, vendor, bus, tier, Renode class. The detail panel lists up to 16 metadata entries as they are — `gui/static/index.html` (ws-catalog), `gui/static/studio.js` (`renderComponents`, `selectComponent`)
- KiCad BOM export exists as a helper (`KiCadBridge.export_bom`); no CLI command or GUI use was seen — `embeddyn/mechatronics/kicad.py`, `cli.py`
- Manufacturing files are *read* (Gerber X2, Excellon, pick-and-place, IPC-D-356, assembly PDF) — `embeddyn/mechatronics/importer/pcb_files/`

**Sourcing APIs**

| Source | Limits and content | Source |
|---|---|---|
| DigiKey Product Information | 120 requests/min, 1,000/day; 429 when exceeded. Page does not list returned fields | [DigiKey developer docs](https://developer.digikey.com/documentation) |
| Mouser Search API | up to 50 results per call, 30 calls/min, 1,000 calls/day | [Mouser API](https://www.mouser.com/api-search/) (search extract) |
| Nexar (Octopart), free Evaluation | includes lifecycle, lead time, datasheets, specs, similar parts, but only up to 100 matched parts | [Nexar plans](https://nexar.com/compare-plans) |
| Nexar Standard / Pro | 2,000 / 15,000 matched parts; Standard has *no* lifecycle, lead time or datasheets; in Pro they cost extra; similar parts only in Evaluation and Enterprise | [Nexar plans](https://nexar.com/compare-plans) |
| JLCPCB/LCSC via the community `jlcparts` catalogue | SQLite with over 450,000 parts, refreshed periodically | [jlcpcb-search-mcp](https://pypi.org/project/jlcpcb-search-mcp/1.1.4/) (third party, search extract) |

- Conflict: Nexar's FAQ gives a *lifetime* limit of 1,000 parts for the evaluation app — [Nexar FAQ](https://support.nexar.com/support/solutions/articles/101000497890-frequently-asked-questions); its plan page says up to 100 — [Nexar plans](https://nexar.com/compare-plans). Another support page explains 100 for a personal and 1,000 for a business e-mail — [Nexar support](https://support.nexar.com/support/solutions/articles/101000492485-getting-free-parts-in-the-api) (search extract)
- Mouser's response is reported to contain `LifecycleStatus` and `SuggestedReplacement` — [third-party page](https://www.claudemarket.ai/skills/aklofas/kicad-happy/mouser). Not confirmed on Mouser's own pages.
- Open-source precedent for provider plug-ins with the user's own keys: Part-DB (Octopart, DigiKey, Farnell, Mouser, TME, LCSC) — [Part-DB providers](https://docs.part-db.de/usage/information_provider_system.html); InvenTree importers for DigiKey, LCSC, Mouser (MIT) — [inventree_part_import](https://awesome.ecosyste.ms/projects/github.com%2F30350n%2Finventree_part_import) (both search extracts)

**Lifecycle practice** (vendor sources, so treat the figures as marketing-grade)
- 30 % of end-of-life events in 2023 came without a change notice — [Altium](https://resources.altium.com/p/component-obsolescence-counterfeit-supply-chain) (search extract)
- A part marked "not recommended for new designs" should start a cross-reference search and a last-time-buy plan; a single-source part found in BOM review needs a risk assessment — [Altium playbook](https://resources.altium.com/p/pcns-last-time-buys-sourcing-controls-playbook) (search extract)
- Ranking factors: criticality, number of approved sources, alternatives, qualification needs, number of products using the part — [Accuris](https://accuristech.com/guides-e-books/how-to-manage-component-obsolescence-and-parts-level-risk/) (search extract)

**Manufacturing hand-off**
- `kicad-cli` 10 exports IPC-2581 (B or C), ODB++, IPC-D-356, pick-and-place, GenCAD, Gerber, drill, STEP and board statistics; `sch erc` and `pcb drc` write JSON and can return exit code 5 on violations; many exports accept `--variant`; `jobset run` runs a saved set — [KiCad 10 CLI manual](https://docs.kicad.org/10.0/en/cli/cli.html)
- IPC-2581 revision C (November 2020) added two-way DFX exchange between designer and manufacturer — [I-Connect007](https://iconnect007.com/article/125462/ipc-releases-ipc2581-revision-c-for-pcb-design/125465/pcb) (search extract)
- Gerber is still described as the dominant format in 2026 — [Atlas PCB](https://www.atlaspcb.com/pcb-ipc-2581-vs-gerber/) (fab marketing, search extract)

**Design for test**
- Published test-point spacing varies widely: roughly 10 to 20 mil for one flying-probe service — [Sierra Circuits](https://www.protoexpress.com/?p=8270); about 75 mil as a cautious starting value — [Altium](https://resources.altium.com/p/designing-for-testability-dft); 2.54 mm for classic bed-of-nails probes — [Cadence](https://community.cadence.com/cadence_blogs_8/b/pcb/posts/how-many-test-points-are-enough-for-effective-in-circuit-testing). All three are search extracts; source-to-number mapping should be re-checked before quoting. The contract manufacturer's document governs.

### Inferences

**Catalog tab: proposed improvements, in priority order**

| # | Improvement | Task it speeds up | embeddyn today | Missing | Effort | Depends on / licence |
|---|---|---|---|---|---|---|
| C1 | **One part record**: MPN, manufacturer, package, ratings, datasheet link, plus which models exist (Renode, SPICE, 3-D, footprint) and how far each is verified | answers "can I simulate it, order it, place it?" in one look | 2,000 or so entries (`docs/reference/lab.md`); parts store in RouteCore; `boardkit/documents.py` finds datasheets | shared schema, columns, filters | M | basis for C2 to C6 and D7 |
| C2 | **Complete project BOM in Design and Catalog**: include circuit parts, assign an MPN to a part or value, list "no part number yet" | ordering a prototype | BOM only in Harness; circuit parts missing | circuit parts in `collect()`, assignment dialog | S to M | RouteCore needs Node 22.5; a BOM view without it is desirable |
| C3 | **Sourcing providers**: stock, price breaks, lifecycle, replacement; cached with date and source; user's own API key; off by default | choosing and re-checking parts | nothing found | provider interface, key storage, cache | M | start with DigiKey and Mouser (free keys); Nexar's free tier is too small for continuous use. **Check each API's caching and display terms first** |
| C4 | **BOM health check** as DRC rules: obsolete/NRND, single source, out of stock, price above limit, no datasheet | design review, production release | DRC engine with waivers | rules on C3 data | S after C3 | C3 |
| C5 | **Alternates**: approved alternates per part, with a comparison of ratings, package and pins, and a re-run of the checks with the alternate's model | shortages | nothing found | field, compare view | M | C1; pin compatibility needs a human sign-off |
| C6 | **Parametric search**: R, C, voltage, package, tolerance; "stocked first" | picking passives | text search plus three filters | parsed values; optional offline JLC/LCSC catalogue | M | data licence of `jlcparts` and LCSC terms not verified |
| C7 | **Own stock**: quantity and place on the shelf, "can I build this today?" | same-day prototypes | nothing found | quantity field, or read InvenTree / Part-DB | S (field), M (link) | InvenTree and Part-DB have APIs |
| C8 | **Order and assembly exports**: distributor cart CSV, assembly BOM and placement in the format of the chosen assembler | ordering | one CSV layout | templates | S | placement comes from the KiCad board |
| C9 | **Import with preview**: map columns of a CSV/KiCad library, show duplicates, undo | bringing a company part list in | `Import library` takes JSON/CSV and reports a count | mapping and preview | S | none |

- Privacy matters here: a BOM sent to a sourcing API reveals the design. Query single part numbers only on request, never the project or board name, and keep the "Local only" setting effective. This matches the present rule for datasheet fetching in `docs/guides/private-library.md`.
- **Do not build** own ODB++ or IPC-2581 writers. For boards kept in KiCad, a "Fabrication pack" button (Design) can call `kicad-cli`: ERC, DRC, BOM and placement per variant, Gerber or IPC-2581, IPC-D-356. Then read the Gerbers back with the existing `importer/pcb_files` and compare nets with the schematic: a check few prototype flows have. Effort M; needs KiCad installed. KiCad is GPL, but it is called as a separate program.
- **Design for test**: a report listing nets without a test point (rails, reset, debug, buses first), with spacing and side as settings per manufacturer. The data is available from `.kicad_pcb` and Gerber import. Effort M. From the same list, a bring-up sheet (rail, expected voltage from simulation, measured value) can be generated. [inference: strong link between simulation and bench]

### Gaps
- API terms on storing and displaying data: Mouser's terms page did not load, DigiKey's were not on the page read. This must be settled before C3.
- Prices of Nexar plans are not shown on the page read. No independent (non-vendor) obsolescence statistics were found.
- SnapEDA, Ultra Librarian, SiliconExpert and Z2Data APIs were not examined.

## 3. How are simulated parts and models obtained quickly?

### Takeaway
The quickest route is the manufacturer's SPICE file with a pin map and a short test; next is fitting a simple model to datasheet points or measurements. The Builder supports only hand-written equations, although the engines for the other routes are already in the repository.

### Cited Findings

**What embeddyn has**
- Builder: input/output pins, parameters, states, equations, RK4 test, templates, start from a catalog component, JSON import/export, private library — `embeddyn/mechatronics/gui/builder.py`, `docs/reference/lab.md` "Component builder"
- A part started from the Catalog gets generic behaviour (scale and offset, or a first-order lag), not that of the real part — `gui/builder.py` (`from_catalog`)
- ngspice is run in LTspice/PSpice compatibility (`ngbehavior=ltpsa`), and `.lib`/`.include` files are followed — `embeddyn/mechatronics/importer/spice_lab.py`
- A board part can carry its maker's `.model`/`.subckt` with a node map; only device lines, `.model`, `.subckt`, `.param` and `.func` pass, because ngspice netlists can run programs — `embeddyn/mechatronics/boardkit/spice.py` (`read_model`)
- FMU export of Python plants and FMU checks: CLI only (`fmu-export`, `fmu-check`) — `embeddyn/mechatronics/fmi_export.py`. Built parts are ordinary plant classes. FMU import is a library part — `gui/parts.py`
- Parameter estimation from bench traces with 95 % confidence intervals: CLI only — `embeddyn/mechatronics/estimation.py`
- Datasheets are fetched and kept for boards — `boardkit/documents.py`. Sensor models from datasheets have their own bench — `docs/reference/sensor-chips.md`, `mechatronics/sensorkit.py`

**What others do**
- KiCad: choose a SPICE file, pick the `.model` or `.subckt`, map pins, override parameters, optionally embed the file in the schematic; IBIS files with min/typ/max corners; a compatibility-mode choice. Encrypted models are not accepted — [KiCad 10 schematic manual](https://docs.kicad.org/10.0/en/eeschema/eeschema.html)
- ngspice: PSpice, HSpice and many LTspice models generally work; encrypted vendor models cannot — [ngspice models page](https://ngspice.sourceforge.io/modelparams.html) (search extract)
- Compatibility is not complete: the modes "are not fully effective" since commercial simulators keep changing — [QUCS-S help](https://qucs-s-help.readthedocs.io/en/latest/subckts-and-ext-models/spice-models/spice-troubleshooting-and-compatibility-modes.html); one bug report has a file that loads in PSpice mode but not with the LTspice option — [ngspice bug 500](https://sourceforge.net/p/ngspice/bugs/500/) (both search extracts)
- Datasheet extraction with language models: D2S-FLOW (2025) reports exact match 0.86, F1 0.92, exact correctness 0.96 for electrical parameters. The abstract does not state data set or part types — [arXiv 2502.16540](https://arxiv.org/abs/2502.16540)
- Curve digitising plus fitting has been shown for GaN HEMT models from PDF datasheets (2025) — [arXiv 2507.21430](https://arxiv.org/abs/2507.21430) (search extract)
- Wokwi custom chips: C compiled to WebAssembly with a JSON pin description; the API is in beta — [Wokwi chips API](https://docs.wokwi.com/chips-api/getting-started) (search extract). No licence statement for the header itself was found.
- SSP 2.0 (December 2024) describes systems of connected FMUs and adds FMI 3.0 co-simulation features; 2.0.1 is dated 5 May 2026 — [SSP 2.0 release](https://ssp-standard.org/news/2024-12-20-ssp-2-0-release/), [SSP docs](https://ssp-standard.org/docs/main/) (search extracts)

### Inferences

**Builder tab: proposed improvements, in priority order**

| # | Improvement | Task it speeds up | embeddyn today | Missing | Effort | Depends on / licence |
|---|---|---|---|---|---|---|
| B1 | **SPICE part wizard**: drop a `.lib`/`.mod`/`.subckt`, pick the model, map pins to the symbol with suggestions, try `ps`/`lt`/`ltpsa`, run a standard test (diode I-V, MOSFET transfer and gate charge, op-amp gain and step), save to My parts and the Circuit palette | the most frequent modelling job in analogue prototyping | loader, compatibility mode, safe filter, node map for boards; palette is a fixed list in `gui/breadboard.py` | wizard, palette from saved parts, test benches | M | keep the vendor file in the user's folder: vendor licences usually do not allow redistribution (check each). Reuse the `read_model` filter for safety; detect encrypted files and say so |
| B2 | **Fit to data**: paste points or a CSV (bench, datasheet curve), choose parameters, fit, show residuals and confidence intervals, save fitted values with their source | models that match the part on the bench | Levenberg-Marquardt with intervals in `estimation.py` | GUI, single-part mode | M | none |
| B3 | **Test benches kept with the part**: stimulus (step, sweep, ramp), expected points with tolerance, run on every save and by `library check` | trust in shared parts | inputs held constant during a test; `library check` for boards | stimulus editor, saved expectations | S to M | none |
| B4 | **Model card**: source, valid range, what is not modelled, verified against what, version; warning when a run leaves the valid range | production use and review | description text only | fields and run-time check | S | shown in Catalog (C1) |
| B5 | **Datasheet assistant**: read the stored PDF, propose parameters with page and quote, user accepts each | filling ratings and defaults | datasheets are fetched for boards | extraction step, review screen | M to L | about one in seven values was not an exact match in the published result, so never accept silently. Offer local operation: datasheets under NDA must not leave the computer |
| B6 | **Lookup tables and simple logic**: 1-D/2-D tables, hysteresis, delay, sample-and-hold, small state machine | LDO, sensor, efficiency maps, comparators | arithmetic expressions and continuous states only | functions in the checked expression language; link to States (CHSM) | S (tables) to M | none |
| B7 | **FMU buttons**: export the built part, import and check an FMU, show its variables as pins | exchange with Simulink, Modelica, other teams | all in the CLI | two buttons and a report | S | PythonFMU3, FMPy; exported FMU needs Python on the other computer (`fmi_export.py`) |
| B8 | **Digital chips**: I2C/SPI peripheral from a register table (Renode model), later WASM chips | firmware before the hardware exists | Renode skeletons and sensor kit outside this tab | register-table form in Builder that calls those tools | L | avoid copying Wokwi's header until its licence is clear |

- B1 first: every part of the path exists except the user interface, and vendor models are what engineers already have.
- B3 and B4 are cheap and turn "my parts" into something a colleague can trust. Without them more models only mean more doubt.
- SSP import/export (on the roadmap) serves few prototype users; keep it behind B7.

### Gaps
- No figures were found on how often vendor SPICE models load unchanged in ngspice. A test with 50 popular models would show whether B1 needs a repair step.
- LTspice behaviour with vendor models, and TI/ADI/Infineon model licences, were not checked.
- 2026 papers on datasheet-to-SPICE were not found by the search used.

## 4. Which interoperability gives the most value?

### Takeaway
KiCad project import first, `kicad-cli` checks and exports second, back-annotation third. The live IPC link to the schematic editor should wait for KiCad 11.

### Cited Findings
- embeddyn reads KiCad netlists and KiCad 6+ schematics, follows nets from devices to MCU pins and writes a Renode project (`mechatronics import`) — `docs/guides/import-a-board.md`, `embeddyn/mechatronics/importer/`. The Lab calls the same importer from the Scan view, but only on a netlist it read from drawings, photos or manufacturing files, without building firmware — `gui/scanview.py` (`import_board`). No GUI route was found for a KiCad project folder with its firmware sources. The board editor takes `.kicad_pcb`, `.ioc` and `.zip` — `gui/boards.py`, `boardkit/importers.py`
- `kicad-export` makes a SPICE netlist, but the user must then edit the sources and write a bindings file by hand; the round trip is open on the roadmap — `docs/guides/kicad.md`, `docs/project/roadmap.md` (R2)
- The KiCad plug-in is only a skeleton with placeholder code — `embeddyn/mechatronics/kicad.py`
- KiCad's IPC API serves only the PCB editor and needs a running GUI in KiCad 9 and 10; schematic editor plug-ins, headless mode and export come with KiCad 11 — [KiCad add-on developer docs](https://dev-docs.kicad.org/en/apis-and-binding/ipc-api/for-addon-developers/)
- Headless operation (`kicad-cli api-server`) was in the development branch in March 2026 — [KiCad forum, post-V10 news](https://forum.kicad.info/t/post-v10-new-features-and-development-news/66611)
- KiCad 10 schematic netlists can be exported as KiCad, XML, Cadstar, OrCAD PCB2, SPICE, PADS and Allegro — [KiCad 10 CLI manual](https://docs.kicad.org/10.0/en/cli/cli.html)
- KiCad 10 imports Allegro, PADS and gEDA/Lepton boards — [KiCad 10.0.0 release](https://www.kicad.org/blog/2026/03/Version-10.0.0-Released/); `kicad-cli pcb import` lists pads, altium, eagle, cadstar, fabmaster, pcad and solidworks — [KiCad 10 CLI manual](https://docs.kicad.org/10.0/en/cli/cli.html)

### Inferences

| # | Improvement | Benefit | Effort | Depends on |
|---|---|---|---|---|
| I1 | **Open a KiCad project in the Lab**: folder or zip, then the full existing import (schematic, `.ioc`, firmware) with its report shown as findings; keep the link to the source and re-import on change | entry point for everybody who already has a board | M | `kicad-cli` for schematics; the import engine exists and Scan already shows how to call it |
| I2 | **Circuit from a KiCad sheet**: choose a sheet or selection, pick which sources are driven by firmware in a form, bindings file written automatically | removes the hand editing described in `docs/guides/kicad.md` | M | B1 for missing models |
| I3 | **KiCad checks in the DRC page**: run `sch erc` and `pcb drc` with JSON, show results beside embeddyn's findings and waivers | one review list | S | KiCad 10 |
| I4 | **Back-annotation file**: changed values and MPNs as a list and CSV for KiCad's symbol fields table | no retyping after tuning | S (list), M (automatic) | direct writing only after KiCad 11 |
| I5 | **Netlist out of Design**: KiCad netlist from boards and circuits, to start the PCB | first step from Lab prototype to PCB | M | needs symbol/footprint mapping (C1). A KiCad netlist writer exists for scans (`importer/schematic_scan/assemble.py`) |
| I6 | **Live link (cross-probing, simulated voltages on the KiCad drawing)** | convenient, not essential | L | wait for the KiCad 11 release |

- Other CAD formats are best reached *through* KiCad's importers rather than by own readers.
- An MCP extension with Lab tools (read schematic, run, DRC, BOM) is a natural follow-up to the existing server: M, after the BOM and review functions have APIs.

**Suggested order over the three tabs**
1. Quick wins (S to M): D2 review rules, C2 complete BOM, I3 KiCad checks, B3/B4 part tests and model card, D6 preferred values.
2. Core (M each): B1 SPICE wizard, C1 part record, D1 run comparison, I1 KiCad project in the Lab, D3 tolerance GUI.
3. Production (M each): C3/C4 sourcing and BOM health, D5 variants, fabrication pack and design-for-test report, D4 difference view, D8 review sheet.
4. Later: B5 datasheet assistant, B8 digital chips, I6 live link.

### Gaps
- No published numbers were found that rank interoperability formats by time saved; the order is a judgement from KiCad's capabilities and embeddyn's code.
- The release date of KiCad 11 was not found.
- `kicad-cli` and `ngspice` were not run, so the present import and compatibility behaviour was not tested.
