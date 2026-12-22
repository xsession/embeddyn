# Production level: series programming, end-of-line test, provisioning, traceability, release control (cross-tab view)

State: 22 December 2026. Repository claims cite file paths (read at commit 72097aa9 plus the checked-out submodules). Most web pages were read through a summarising fetch tool; items marked **[snippet]** were seen only as a search-result extract, not on the opened page. "No hit" means a text search of tracked files, which cannot prove absence.

Effort scale (my estimate, one developer who knows the code): **S** = days, **M** = 1 to 3 weeks, **L** = more than a month.

## What does embeddyn have today, and what is missing for production?

### Takeaway
embeddyn programs, debugs and measures **one** device at a time and has good content-addressed storage, but nothing in it knows an individual physical unit. The missing core is one unit record (serial number, firmware, bitstream, configuration, test result); series programming, test and traceability all hang on it.

### Cited Findings
**Programming**
- Debug probe tab = OpenOCD Studio: session setup, probe detection with serial numbers, NOR/NAND program and verify, memory, registers, RTT, SVF/XSVF playback, and an exportable log of every command — `externals/openocd/gui/README.md` (Feature coverage)
- FPGA loader tab = openFPGALoader Control Center: SRAM/flash load, verify, protect, probe inventory, per-probe chain detection, job history and command log — `externals/openFPGALoader/gui/README.md`
- That job history is an in-memory map in the server, so it does not survive a restart; there is no per-unit key — `externals/openFPGALoader/gui/server/index.ts` (line 30, `/api/jobs`)
- The command line lists ST-LINKs by serial number, reads the chip ID without halting, and writes an OpenOCD configuration bound to one probe (`--serial`) — `embeddyn/mechatronics/stm32debug.py`, `docs/tools/openocd.md`
- OpenOCD has option-byte commands at driver level (for example `option_read`, `option_write`) — `externals/openocd/src/flash/nor/stm32l4x.c`. No option-byte page or template was found in the studio (`externals/openocd/gui/src`). The fork refuses STM32H5 PRODUCT_STATE changes — `docs/tools/openocd.md`
- 1,200 programming targets with IDCODEs or JEDEC ids are catalogued — `embeddyn/local/assets/programmer-targets.json`, `docs/reference/lab.md` (Debug probe and FPGA loader)
- JTAG programming can be rehearsed without hardware: emulated FPGA, CPLD and PROM chains with their flash — `embeddyn/mechatronics/jtag.py`, `docs/tools/openfpgaloader.md`
- `embeddyn/mechatronics/identity.py` is about **part** names (which strings mean the same chip), not device identity.

**Test**
- `verification.py` checks **models**: energy balance, convergence, golden waveforms, scenarios with min/max expectations — `embeddyn/mechatronics/verification.py`
- `sensor_bench.py` compares sensor models with drivers inside Renode, not on real boards — `embeddyn/mechatronics/sensor_bench.py`
- The HIL layer is a device protocol, a mock device and a fail-safe output gate (limits, watchdog, emergency stop, arming); no real instrument driver is in the folder — `embeddyn/mechatronics/hil/devices.py`, `hil/safety.py`. The roadmap lists "HIL step with real hardware" as missing (row 15) — `docs/project/roadmap.md`
- Yield exists for **simulated** units: Monte Carlo with Wilson intervals and Sobol indices — `docs/reference/tolerance.md`
- Monitor accepts measurements from any program via `POST /api/sessions/{id}/telemetry` or tagged output lines — `docs/OBSERVABILITY.md`
- No hits in embeddyn's own sources for SCPI, OpenHTF, BSDL, barcode, Cpk, SBOM or CycloneDX. OpenHTF, labgrid and Robot Framework appear only in an older research note — `docs/project/research/notes/comms-hil-ci-and-twin.md`

**Board and fixture data**
- The importer reads Gerber, drill, pick-and-place and IPC-D-356; IPC-D-356 gives exact pins, nets and pad positions — `docs/guides/pcb-files.md`, `embeddyn/mechatronics/importer/pcb_files/`
- The board importer **discards** test points: references starting `TP` and names containing `TestPoint` are classified as "not worth a place on the card" — `embeddyn/mechatronics/boardkit/importers.py` (line 375, `classify`)
- The design rule check covers wiring, placement and project-defined rules — `embeddyn/mechatronics/drc/` (`logic.py`, `physical.py`, `custom.py`)
- The Harness tab already exports wire lists, a cut list, a net table and a workbook with a Continuity sheet, and keeps immutable revisions — `externals/route_core/README.md`, `externals/route_core/docs/AUTOMATION.md`

**Traceability and release**
- Two SQLite stores exist: Studio (`assets` keyed by SHA-256, `sessions`, `telemetry`, `logs`, `analyses`) in `embeddyn/local/store.py`, and mechatronics (`runs`, `parameters`, `artifacts`, `artifact_links`, `calibrations`, `evidence_reports`) in `embeddyn/mechatronics/storage/database.py`. Neither has a table for physical units, lots or test results.
- `requirements-verify` and `evidence-report` check requirements against computed metrics and register a Markdown report by hash — `docs/reference/cli.md`, `embeddyn/mechatronics/cli.py`. Signed and PDF reports, backups, retention and bundle import/export are open items (rows 16, 17) — `docs/project/roadmap.md`
- One BOM per project with maker part numbers and CSV export — `docs/reference/lab.md` (Harness: BOM), `embeddyn/mechatronics/partsbom.py`
- embeddyn's own releases carry SHA256SUMS and its dependencies are pinned — `.github/workflows/release.yml`, `embeddyn.lock.json`. This covers embeddyn, not the user's product.
- Firmware RE computes SHA-256 of an image and flags possible embedded passwords, API keys and private-key markers — `embeddyn/local/firmware.py` (lines 58, 506 to 508)
- The user guide lists what to record by hand for traceability (commit, firmware hash, tool versions, settings) — `docs/user/PROJECTS_AND_DATA.md` (Provenance rules of thumb)

**Security of a shared station**
- Loopback is the default; remote mode uses one random bearer token, and anyone with API write access and the token can run tools as the Studio user — `docs/SECURITY_LOCAL.md`. The page describes no users or roles.

### Inferences
- The two stores, hashing, probe inventory, BOM and IPC-D-356 reader are reusable. The work is mostly a data model and a sequencer, not new low-level programming code.
- `verification.py`'s `expect: [{metric, min, max}]` form is a natural limit syntax for real tests, so one requirement could be checked in simulation and at end of line.
- An operator should not see the full Lab: with one token there is no separation between "run the test" and "change the firmware".

### Gaps
- Nothing was run; the state of the tools on real hardware was not checked.
- The JavaScript front end and submodules were searched by keyword only.

## Which concrete capabilities should be added, and in which tab?

### Takeaway
Build one new cross-tab function, **Production** (releases, units, station, results), and keep the additions to existing tabs small. Order: unit record and release bundle, then single-station program and test, then parallel probes, fixtures and compliance outputs.

### Cited Findings
Each item: task, evidence, today, missing, effort, dependencies. Evidence links are repeated and expanded in the later sections. "Today" file paths are in the section above unless given.

**P1. Unit record and lot ledger** — new cross-tab function; shown in Logs
- Task: answer "what exactly is in unit 0137?" and find affected units after a defect.
- Evidence: a factory-programming guide lists "no per-unit record linking serial number, test result, image hash and date" among the errors — [DEV Community, sourcing firm, June 2026](https://dev.to/china-sourcing-agents/production-programming-flashing-firmware-at-the-factory-1cfg). CRA Art. 13(15) requires a type, batch or serial number or other identifier — [CRA Art. 13](https://www.european-cyber-resilience-act.com/Cyber_Resilience_Act_Article_13.html)
- Today: hashed assets and runs, no units. Missing: tables for unit, lot, station, operation, measurement, rework; append-only history; CSV/JSON export; backup.
- Effort M. No new dependency (SQLite in the standard library).

**P2. Release bundle ("golden release")** — cross-tab; inputs from Design, Pins, HDL, Harness, Firmware RE
- Task: freeze one approved set: board revision, BOM, firmware, bootloader, bitstream, option bytes, harness revision, test plan, tool versions, each by hash; station runs only approved bundles.
- Evidence: the same guide describes a 1,000-unit run shipped with the engineer's debug build because no production image was specified (anecdote) — [DEV Community](https://dev.to/china-sourcing-agents/production-programming-flashing-firmware-at-the-factory-1cfg)
- Today: SHA-256 store, artifact links, BOM. Missing: manifest format, approve/withdraw state, diff between two releases, signature on the manifest.
- Effort M. Signature needs a library or external tool (choice open).

**P3. Station mode for programming (one target)** — Debug probe and FPGA loader
- Task: connect, check chip ID, erase, program, verify, write unit data, set protection, log, next; no typed parameters.
- Evidence: STM32CubeProgrammer has an Automatic mode with incrementing serial numbers — [ST user manual 2.23](https://dev.st.com/stm32cube-docs/prog/2.23.0/en/docs/markup/CubeProg_UserManual/Automatic_mode.html) **[snippet]**
- Today: every step exists as a manual action. Missing: a stored recipe, loop, pass/fail screen, counter, link to P1.
- Effort M. OpenOCD is GPL-2.0-or-later and openFPGALoader Apache-2.0 (`docs/tools/`); both already run as separate processes.

**P4. Per-unit data injection** — Debug probe; layout defined in Pins or project
- Task: serial number, MAC, calibration and keys written per unit without rebuilding.
- Evidence: SEGGER patch data (serials, MACs, licence keys applied over the base image) — [SEGGER Flasher ATE](https://www.segger.com/products/production/flasher/models/gang-programmer-flasher-ate/); Espressif builds per-device NVS images from a CSV — [ESP-IDF Manufacturing Utility](https://docs.espressif.com/projects/esp-idf/en/v5.2-beta2/esp32s3/api-reference/storage/mass_mfg.html) **[snippet]**
- Today: raw memory write only. Missing: number allocator with reserved ranges and no reuse, field layout (address, size, endianness, checksum), read-back compare, duplicate refusal.
- Effort M (S for plain serial/MAC; keys depend on P10).

**P5. Option bytes, fuses and lock step with a safety gate** — Debug probe, Pins
- Task: set boot, watchdog, brown-out and read protection the same on every unit, last in the sequence.
- Evidence: advice to enable read-out protection as the final programming step — [DEV Community](https://dev.to/china-sourcing-agents/production-programming-flashing-firmware-at-the-factory-1cfg)
- Today: OpenOCD driver commands. Missing: decoded view per family, expected-versus-read compare, dry run, explicit confirmation of irreversible levels, practice-unit mode.
- Effort M for STM32 L4/G4/F4-type parts, L across vendors.

**P6. Several probes in parallel (soft gang)** — Debug probe, FPGA loader
- Task: program 2 to 8 boards in one handling.
- Evidence: SEGGER sells up to 10 parallel channels on the Flasher ATE — [SEGGER](https://www.segger.com/products/production/flasher/models/gang-programmer-flasher-ate/); TI documents using several probes at once by selecting each by serial number — [TI application note](https://software-dl.ti.com/ccs/esd/documents/application_notes/appnote-uniflash_multiple_boards.html) **[snippet]**
- Today: probe serial selection exists; the Lab starts one studio process (`embeddyn/mechatronics/gui/programmers.py`). Missing: job per probe, ports per process, fixed slot-to-probe map, per-slot result.
- Effort M, after P3.

**P7. Test sequencer for real units** — new Production function; Monitor for live traces; Control and Motors supply limits
- Task: power, current, program, communication, sensor, actuator, calibrate, result; with limits, retry policy and timeout.
- Evidence: OpenHTF offers phases, measurements with limits, attachments and plugs, Apache licence, version 1.6.3 of 8 October 2026 — [PyPI](https://pypi.org/project/openhtf/)
- Today: scenario/expect syntax, telemetry intake, HIL safety gate. Missing: phases against hardware, instrument drivers, records per unit.
- Effort L from scratch; M as an adapter around OpenHTF. Recommendation: optional OpenHTF extra, own YAML limits, results into P1.

**P8. Operator screen** — UI tab as the editor, Production as the runtime
- Task: one person runs the station without knowing the tool.
- Evidence: bunnie Huang reports that an ambiguous flashing light let failed units through and cut throughput to about one unit per 5 minutes; an audible chime fixed it — [Exclave, 2018 (older)](https://www.bunniestudios.com/blog/2018/exclave-hardware-testing-in-mass-production-made-easier/)
- Today: UI designer makes panels; nothing is wired to a test run. Missing: full-screen page with scan field, slot grid, large PASS/FAIL, sound, operator name, next instruction, and an operator token that cannot edit releases.
- Effort M. A barcode reader that acts as a keyboard needs no driver.

**P9. Yield, failure Pareto, Cpk** — Monitor (plots) and Logs (filter, export)
- Task: see which test fails most and which limit is too tight.
- Evidence: NIST formula and sample guidance — [NIST handbook](https://www.itl.nist.gov/div898/handbook/pmc/section1/pmc16.htm)
- Today: histogram view, simulated yield with Wilson intervals. Missing: first-pass and final yield, Pareto, Cpk **with its interval**, measured spread next to `tolerance` prediction.
- Effort S to M after P1. The comparison of predicted and measured spread is where embeddyn could be distinctive.

**P10. Signing and key handling** — Firmware RE (check), Production (use)
- Task: only signed images reach units; keys never sit in the project folder.
- Evidence: MCUboot's distributed development key must never be used in production — [MCUboot imgtool](https://docs.mcuboot.com/imgtool) **[snippet]**; sending signing keys to a manufacturer is listed as an error — [DEV Community](https://dev.to/china-sourcing-agents/production-programming-flashing-firmware-at-the-factory-1cfg)
- Today: Firmware RE flags key-like strings. Missing: parse the MCUboot header and signature entries, warn on the known development key, call an external signer, block unsigned release bundles.
- Effort S for the checks, M for signing by an external command or token.

**P11. SBOM and vulnerability list** — Production (release), Firmware RE, Settings
- Task: component list per firmware build, and "which released units contain library X?".
- Evidence: Annex I Part II asks for a machine-readable SBOM of at least top-level dependencies — [CRA Annex I](https://www.european-cyber-resilience-act.com/Cyber_Resilience_Act_Annex_1.html); Zephyr's `west spdx` writes SPDX 2.2 to 3.1 — [Zephyr docs](https://docs.zephyrproject.org/latest/develop/west/zephyr-cmds.html)
- Today: hardware BOM only; Pins can generate Zephyr projects. Missing: import SPDX/CycloneDX, attach to the release, a hand-made list for bare-metal projects, search by component.
- Effort S to import and attach, M with vulnerability lookup (network use must be opt-in in a local tool).

**P12. Test points and design-for-test check** — Design (board import, rules), Pins
- Task: before ordering boards, find nets with no test access.
- Evidence: missing test pads are a named issue; key signals should have pads — [Predictable Designs](https://predictabledesigns.com/?p=39214) **[snippet]**
- Today: IPC-D-356 positions are read, but `TP` parts are dropped. Missing: keep them, classify nets (power, reset, SWD/JTAG, UART, boot), rules for access, side, spacing and size, coverage percentage.
- Effort S to M. Pure Python on existing data; best value per effort for prototyping.

**P13. Fixture generator** — Mechanical (SolidCraft), Harness (fixture wiring)
- Task: pogo-pin plate from board data instead of drawing it by hand.
- Evidence: OpenFixture makes a laser-cut fixture (DXF and 3-D) from a `.kicad_pcb` — [OpenFixture](https://github.com/tinylabs/openfixture)
- Today: board outline, holes, exact 3-D board, parametric CAD, harness editor. Missing: probe plate, locating pins from tooling holes, clearance for tall parts, probe BOM, pin-to-tester wire list.
- Effort M after P12. OpenFixture is CC BY-SA 4.0, a share-alike licence: reimplement rather than copy.

**P14. Boundary scan** — Debug probe, with nets from Design
- Task: find opens and shorts under BGAs without firmware.
- Evidence: Viveris scanner supports BSDL, pin sampling and driving, scripting — [GitHub](https://github.com/viveris/jtag-boundary-scanner)
- Today: SVF/XSVF playback of files made elsewhere, IDCODE catalogue, emulated chains. Missing: BSDL parser, live pin view, SAMPLE and EXTEST, interconnect vectors from the netlist.
- Effort M for pin view and sample; L for interconnect test. The Viveris code is GPL-3.0: keep it a separate process, or write an own BSDL reader for this Apache-2.0 repository (`LICENSE`).

**P15. Harness end-of-line test** — Harness
- Task: continuity and miswire test of each cable.
- Evidence: internal; the Continuity sheet already exists.
- Missing: export as a test plan for P7, and a simple tester mapping. Effort S to M.

**P16. Label printing** — Production, Harness
- Task: serial number on the unit straight after passing.
- Evidence: issue the serial only after all tests pass, so that it acts as proof — [Exclave](https://www.bunniestudios.com/blog/2018/exclave-hardware-testing-in-mass-production-made-easier/); print the label at the programming station — [DEV Community](https://dev.to/china-sourcing-agents/production-programming-flashing-firmware-at-the-factory-1cfg)
- Today: label printer files are listed as still open in RouteCore (`externals/route_core/docs/AUTOMATION.md`, Section 15 note).
- Effort S for a printable page with a code; M for printer languages.

**P17. Rehearse the station in emulation** — Emulation, FPGA loader, States
- Task: debug the recipe, operator screen and failure paths before boards arrive.
- Evidence: internal; Renode, the emulated JTAG chain and fault injection exist (`docs/reference/faults.md`).
- Missing: running P7 against an emulated board with injected faults to prove that each test **fails when it should**.
- Effort S to M after P7. I found no comparable feature in the tools reviewed, but did not search for it specifically.

**P18. Instrument drivers** — Monitor, RF/EMC
- Task: read supply current, voltage and frequency automatically.
- Today: no SCPI hits. Missing: a small SCPI-over-TCP client and a driver interface behind `HilDevice`.
- Effort S for LAN instruments, M with USB (PyVISA; licence not checked here).

**Tabs with small or no production role**

| Tab | Suggested addition |
|---|---|
| Design | P12 rules; board revision field used by P2 |
| Monitor | P9 plots; limit lines from the test plan |
| RF/EMC | conducted pre-check of a radio unit against a stored mask, as one P7 step |
| Firmware RE | P10 checks; "is this dump the released image?" compare by hash and by section |
| Emulation | P17 |
| Catalog | per-target notes: protection levels, unique ID address |
| Builder, LEDs, Control, States | supply test steps (LED pattern, step response limits, state model of the station); no new page |
| HDL | emit the bitstream hash and build ID into P2 |
| Logs | persistent operation log per unit and station; import the two programmers' logs |
| Settings | station name, number ranges, backup location, operator token |

### Inferences
- Suggested order by value and dependency: P1, P2, P3 with P4 (serial and MAC), P12, P8, P7, P9, P10 checks, P11 import, then P6, P13, P16, P18, P5 widening, P14, P15, P17.
- P1 to P4 plus P8 make a usable pilot station. P7 can start as "run this Python script, read JSON measurements".
- Do not aim at a factory execution system. Export results and stop there.

### Gaps
- Efforts are estimates, not derived from the project's history.
- No user interviews; priorities assume a small team that builds or finishes boards itself.

## Gang and series programming: what do current tools do?

### Takeaway
Professional tools share one pattern: a locked job, per-unit patch data, verify, a limit on the count and a log line per cycle. Secure variants add encrypted images and a hardware counter so an untrusted factory cannot overbuild.

### Cited Findings
- SEGGER Flasher ATE: 1 to 10 modules in parallel, each with its own configuration and image and started independently. The page marks it as a legacy product with ATE2 as successor — [SEGGER](https://www.segger.com/products/production/flasher/models/gang-programmer-flasher-ate/)
- Its log records result, duration and serial number, with extra detail on failure; control is by RS232, handshake lines or Telnet — [SEGGER](https://www.segger.com/products/production/flasher/models/gang-programmer-flasher-ate/)
- Flasher Hub: up to 24 Flasher Compact channels — [SEGGER Hub-4](https://www.segger.com/products/production/flasher/tools/flasher-hub-4/) **[snippet]**
- Hub patch file: up to 4 patches per line, each up to 32 bytes; a one-off patch can be sent by command — [SEGGER KB](https://kb.segger.com/Flasher_Hub_-_Patch_data) **[snippet]**
- `SERIAL.TXT` holds the next serial number to program — [SEGGER KB](https://kb.segger.com/Flasher/UM08022/Working_with_Flasher) **[snippet]**
- Authorized Flashing: images load once into an area that cannot be read back, and a count-down file limits cycles — [SEGGER KB](https://kb.segger.com/Flasher_-_Authorized_flashing), [limit file](https://kb.segger.com/Flasher_Hub_-_Limit_programming_cycles) **[snippet]**
- STM32CubeProgrammer Automatic mode increments a hexadecimal serial per target, stops when the field is exhausted, and cannot be used with more than one ST-LINK connected — [ST manual 2.23](https://dev.st.com/stm32cube-docs/prog/2.23.0/en/docs/markup/CubeProg_UserManual/Automatic_mode.html) **[snippet; the page timed out when opened]**
- Its command-line `sn` option selects the probe, not the unit number — [ST community](https://community.st.com/t5/stm32-mcus-products/parallel-programming-over-usb-dfu-using-stm32cubeprogrammer-cli/td-p/848193) **[snippet, forum]**
- ST secure firmware install: the firmware owner stores the key and the number of allowed installs in an HSM card; each card stops permanently after that count — [ST AN4992](https://www.st.com/resource/en/application_note/dm00413494.pdf) **[snippet]**
- ST material found in search says CubeProgrammer is not certified for production lines but can be used to test secure install — [ST wiki, SFI](https://wiki.st.com/stm32mcu/wiki/Security%3ASFI) **[snippet; which ST page carries the sentence was not confirmed]**
- TI UniFlash can generate a standalone command-line package for a deployment machine, run with `dslite` — [TI quick start](https://software-dl.ti.com/ccs/esd/uniflash/docs/latest_qsguide.html) **[snippet]**
- Espressif: a configuration CSV plus a values CSV with one row per device produce per-device NVS images, optionally encrypted; flashing is a separate step — [ESP-IDF](https://docs.espressif.com/projects/esp-idf/en/v5.2-beta2/esp32s3/api-reference/storage/mass_mfg.html) **[snippet; 5.2 beta documentation, older]**

### Inferences
- The reported single-ST-LINK limit of Automatic mode leaves a gap for 2 to 8 cheap probes with serial numbering; P6 with P4 fills it.
- A counter in embeddyn's own database is bookkeeping, not protection. Against an untrusted factory only a hardware mechanism (vendor HSM, secure programmer) helps; embeddyn should record such a run, not imitate it.
- For 10 to 500 units, programming time is rarely the limit; handling and wrong settings are. Parallel programming is therefore lower priority than a locked recipe. (Judgement, not measured.)

### Gaps
- Exact CubeProgrammer command-line syntax, UniFlash serial numbering and TI's dedicated gang programmers were not confirmed.
- Prices of production programmers were not collected.
- OTP and eFuse handling for other vendors (NXP, Nordic, Microchip) was not researched.

## Test sequencing and results: which framework and which record?

### Takeaway
OpenHTF is the closest fit (Python, Apache licence, limits and attachments built in, release in October 2026). OpenTAP is stronger for multi-instrument benches but is .NET. Use Cpk only with its uncertainty: at pilot volume it proves little.

### Cited Findings
- OpenHTF 1.6.3, 8 October 2026, Python 3.10 or newer; tests, phases, measurements, attachments, plugs, stations; any out-of-limit value fails the run — [PyPI](https://pypi.org/project/openhtf/)
- OpenTAP core is MPL 2.0 — [OpenTAP FAQ](https://doc.opentap.io/FAQ/Readme.html) **[snippet]**
- OpenTAP's Operator Panel runs test plans for manufacturing; its documentation mentions a TAP_Engine licence for execution, so the panel is not simply free — [OpenTAP docs](https://doc.opentap.io/operator-panel/) **[snippet]**
- OpenTAP 9.29 moved to .NET 9 and brought graphical tools to Linux through a Keysight product — [OpenTAP news](https://news.opentap.io/opentap-version-9-29-release) **[snippet]**; 9.34 is the newest version seen — [OpenTAP news](https://news.opentap.io/opentap-9-34-available) **[snippet]**
- WATS, a commercial result database, provides an OpenTAP result listener — [WATS support](https://support.wats.com/hc/en-us/articles/28181036684060-OpenTAP-Result-Listener) **[snippet]**
- TestStand: NI pages show quote-based pricing and, in one undated listing, a development system at 2,380 USD per year — [NI](https://ni.com/en/shop/electronic-test-instrumentation/application-software-for-electronic-test-and-instrumentation-category/what-is-teststand/select-license.html) **[snippet, undated: treat as indicative]**
- Cpk = min((USL − mean)/3s, (mean − LSL)/3s), assuming normal data. NIST: about 50 independent values for the index to be usable, and 100 or more recommended for capability studies — [NIST](https://www.itl.nist.gov/div898/handbook/pmc/section1/pmc16.htm)
- Approximate interval: Cpk ± z·sqrt(1/(9n) + Cpk²/(2(n−1))) — [NIST](https://www.itl.nist.gov/div898/handbook/pmc/section1/pmc16.htm)

### Inferences
- My calculation with that formula for an observed Cpk of 1.33 at 95 %: n = 30 gives about 0.97 to 1.69, n = 50 about 1.05 to 1.61. A 30-unit pilot cannot prove 1.33, so the page must show the interval or refuse below a minimum count.
- pytest suits firmware and bench regression by developers: it answers "does the code work?", while a production sequencer answers "is this unit good?" and needs operator prompts, unit IDs and measurement records. Robot Framework fits keyword-style acceptance tests. (Judgement; no direct comparison source found.)
- Minimum record: unit serial, lot, release ID and hashes, station, fixture ID, operator, start and end, sequence version, per-measurement name/value/unit/limits/result, attachments, retry number, final result. Store as SQLite rows and one JSON file per run; CSV for spreadsheets.
- Retest policy belongs in the sequence: store every attempt, count first-pass yield separately, and require a rework note before a further attempt.

### Gaps
- OpenHTF's current web interface and output formats were not confirmed from its documentation.
- Formal exchange formats (ATML/IEEE 1636.1, STDF) were not researched.
- Robot Framework and pytest-embedded as production tools: no good source found.

## Fixtures: bed of nails from board data, boundary scan, design for test

### Takeaway
embeddyn already reads the data a fixture needs, but throws test points away. Keeping them gives a design-for-test check cheaply; plate generation and boundary scan follow.

### Cited Findings
- kicad-testpoints exports pads and vias as test points in a placement-like format, by command line or KiCad plugin — [GitHub](https://github.com/snhobbs/kicad-testpoints) **[snippet; licence not checked]**
- OpenFixture needs the `.kicad_pcb`, material and board thickness; it outputs a 3-D model and a laser-cut DXF; 33 commits, no releases, CC BY-SA 4.0. Its stated requirement of OpenSCAD 2015.03 suggests that it is old — [GitHub](https://github.com/tinylabs/openfixture)
- bunnie Huang: test-point accuracy of about ±1 mm must hold over thousands of cycles, so points can stay under 2 mm; a jig can need as much design effort as the product; a servo that pressed a button wore out and was replaced by hand operation — [Exclave, 2018 (older)](https://www.bunniestudios.com/blog/2018/exclave-hardware-testing-in-mass-production-made-easier/)
- Functional tests can miss faults such as a missing pull-up or a wrong capacitor value — [Predictable Designs](https://predictabledesigns.com/?p=39214) **[snippet]**
- One project log reports that pogo pins on perfboard "failed miserably" — [Hackaday.io](https://hackaday.io/project/181311/log/197353-behind-the-scenes) **[snippet; the exact log page was not confirmed]**
- Viveris JTAG Boundary Scanner: GPL-3.0; FTDI FT2232H and J-Link probes; BSDL auto-load; scripting; I2C, SPI and MDIO over the pins; socket control — [GitHub](https://github.com/viveris/jtag-boundary-scanner)
- pyjtagbs wraps it for Python — [GitHub](https://github.com/colinoflynn/pyjtagbs) **[snippet]**
- UrJTAG reads BSDL files and has IEEE 1532 extensions — [UrJTAG book](https://urjtag.sourceforge.io/book/_urjtag.html) **[snippet]**

### Inferences
- Boundary scan pays off with BGAs, FPGAs and larger MCUs. For a two-layer board with a QFP, a pogo fixture and functional test find more per hour invested.
- Fixture data should carry its own revision and ID and be tied to the board revision, since a wrong fixture pairing is itself an error source.
- Measured supply current before programming is the cheapest first test: it catches shorts before the USB port or probe is stressed.

### Gaps
- IEEE 1149.x and IPC fixture or test-pad standards were not read (paywalled); no numeric pad-size or spacing rule from a standard is given here.
- BSDL files' redistribution terms per vendor were not checked; assume users supply their own.

## Traceability, release control and the Cyber Resilience Act

### Takeaway
Dates confirmed as of the Commission's pages updated 23 November 2026: reporting duties apply **since 11 September 2026**, also for products already on the market; the main obligations apply **from 11 December 2027**. The unit record, release bundle and SBOM import (P1, P2, P11) are the parts a tool can supply.

### Cited Findings
**Dates and reporting**
- In force 10 December 2024; reporting from 11 September 2026; main obligations from 11 December 2027 — [European Commission](https://digital-strategy.ec.europa.eu/en/policies/cyber-resilience-act)
- Manufacturers report actively exploited vulnerabilities and severe incidents: early warning in 24 hours, notification in 72 hours, final report within 14 days of a corrective measure (vulnerabilities) or one month after the 72-hour notification (incidents) — [European Commission, reporting](https://digital-strategy.ec.europa.eu/en/policies/cra-reporting)
- Reports go once through ENISA's Single Reporting Platform, operational since 11 September 2026 — [European Commission, reporting](https://digital-strategy.ec.europa.eu/en/policies/cra-reporting)
- Products placed on the market before 11 December 2027 fall under the other requirements only if substantially modified afterwards, but Article 14 reporting covers them regardless — [CRA Art. 69](https://www.european-cyber-resilience-act.com/Cyber_Resilience_Act_Article_69.html)

**What touches a production tool**
- Technical documentation kept at least 10 years or for the support period, whichever is longer (Art. 13(13)); procedures so that series production stays in conformity (13(14)); type, batch or serial number (13(15)); support period at least five years unless expected use is shorter (13(8)); due diligence on third-party and open-source components (13(5)) — [CRA Art. 13](https://www.european-cyber-resilience-act.com/Cyber_Resilience_Act_Article_13.html)
- Annex I: no known exploitable vulnerabilities at delivery, secure default configuration with reset, integrity protection, reduced attack surface, security updates; machine-readable SBOM covering at least top-level dependencies; secure update distribution — [CRA Annex I](https://www.european-cyber-resilience-act.com/Cyber_Resilience_Act_Annex_1.html)
- Fines up to 15 million EUR or 2.5 % of worldwide turnover for breaching Annex I, Art. 13 or 14. Art. 64(10) relieves micro and small enterprises for missing the first deadlines in Art. 14(2)(a) and 14(4)(a); how that interacts with paragraph 2 is unclear in the text read — [CRA Art. 64](https://www.european-cyber-resilience-act.com/Cyber_Resilience_Act_Article_64.html)
- The Commission published non-binding guidance on 27 July 2026 — [European Commission](https://digital-strategy.ec.europa.eu/en/policies/cyber-resilience-act); a law firm's summary says a design made before the CRA is not out of scope for that reason, and that existing measures may suffice after a risk assessment — [Orrick, September 2026](https://www.orrick.com/en/Insights/2026/09/EU-Cyber-Resilience-Act-New-Guidance-Clarifies-Scope-Reporting)

**Standards and tools**
- IPC-1782B (September 2023) defines four traceability levels, from basic to comprehensive, chosen by risk — [IPC-1782B contents](https://www.ipc.org/TOC/IPC-1782B_TOC.pdf) **[snippet]**; shops can start basic and move up — [iconnect007](https://iconnect007.com/article/102569/applying-the-new-ipc-standard-for-traceability-makes-compliance-and-reporting-easier/102572/smt) **[snippet]**
- `west spdx` records source files, artifacts, relations, licences and hashes; SPDX 2.3 is the default; it needs `CONFIG_BUILD_OUTPUT_META` — [Zephyr](https://docs.zephyrproject.org/latest/develop/west/zephyr-cmds.html)
- imgtool wants direct access to the private key according to a forum post, with upstream work on HSM support — [Nordic DevZone](https://devzone.nordicsemi.com/f/nordic-q-a/123846/using-mcuboot-with-secure-private-key) **[snippet]**; Infineon documents an external-signature flow — [Infineon](https://documentation.infineon.com/modustoolbox/docs/qrv1749831010063) **[snippet]**

### Inferences
- Units sold in the EU today with network or device connections likely already carry a reporting duty. The practical question "which serial numbers contain the affected version?" needs P1 and P11 now, not in 2027.
- A pilot run sold after 11 December 2027 would face the full requirements; there is no volume threshold in the articles read. Whether a given product or an unsold prototype is in scope needs legal advice.
- embeddyn can prepare evidence but must not label a product "CRA compliant".
- Reproducible builds are not named in the parts of the CRA read. They are good practice: rebuild twice, compare hashes, record compiler version and flags in P2. A "rebuild and compare" button is an S-size item if the firmware folder has a build command.
- Ten-year retention argues for plain exports (JSON, CSV, PDF) beside SQLite, and for the backup and retention work already open on the roadmap.

### Gaps
- EUR-Lex returned an empty page, so articles were read on an unofficial mirror; check wording against the Official Journal text (Regulation (EU) 2024/2847).
- SBOM format rules and the state of harmonised standards were not confirmed. A proposed EU single reporting entry point ("Digital Omnibus") was described as still in legislation in autumn 2026; nothing newer was found.
- The Radio Equipment Directive's cybersecurity rules (EN 18031), relevant for radio products, were not researched.
- Whether embeddyn itself falls under the CRA was not examined.

## What do small manufacturers actually use, and where do errors arise? The path from prototype to pilot run

### Takeaway
Evidence on what small firms use is anecdotal: scripts, a small computer in a jig, vendor programmers, spreadsheets. Reported errors are mostly about control, not technology: wrong image, unclear pass signal, retest until pass, no record.

### Cited Findings
- Example of a small-volume jig: NeTV2's tester is a Raspberry Pi inside the jig that starts its test software at boot — [Exclave, 2018 (older)](https://www.bunniestudios.com/blog/2018/exclave-hardware-testing-in-mass-production-made-easier/)
- Errors reported there: an ambiguous status light; operators retesting failed units without repair; drift of a mechanical actuator that led to returns; a firmware driver change that broke the tester; test-mode settings at risk of remaining in shipped firmware after reordering — [Exclave](https://www.bunniestudios.com/blog/2018/exclave-hardware-testing-in-mass-production-made-easier/)
- Advice there: store a circular log of test runs on the product itself; expect to reorder tests — [Exclave](https://www.bunniestudios.com/blog/2018/exclave-hardware-testing-in-mass-production-made-easier/)
- Errors listed by a sourcing firm (promotional author, plausible but unverified): debug build shipped, flash left unlocked, counts not reconciled, failed units reworked and shipped without quarantine — [DEV Community](https://dev.to/china-sourcing-agents/production-programming-flashing-firmware-at-the-factory-1cfg)
- Keep manufacturing firmware separate from the application, lock it between EVT and DVT, load the application at the last station. PVT units can be sold and so need launch firmware. The article gives durations of about 8 weeks for EVT and 6 to 8 weeks each for DVT and PVT — [Memfault article, now on Nordic's site](https://nrfcloud.nordicsemi.com/blog/accelerating-iot-device-development-through-npi-and-firmware-milestones/)
- Steps between prototype and production include freezing the design, design for test, manufacturing firmware, fixtures and EVT/DVT/PVT — [Predictable Designs](https://predictabledesigns.com/10-hidden-steps-between-a-working-prototype-and-mass-production/)

### Inferences
Realistic path for a small team (my synthesis; quantities are judgement, no source gave unit counts):

| Stage | Units | Work | Lab support today | Needed |
|---|---|---|---|---|
| 1. Prototype | 1 to 5 | bring-up by hand; note each board's defects | Design, Pins, Debug probe, FPGA loader, Emulation | P1 in light form: a number on every board from the first |
| 2. Test-ready design | before the next board order | test pads, tooling holes, programming header, test commands in firmware | board import, design rules | P12 |
| 3. Engineering batch | 5 to 20 | locked recipe, serial and MAC, scripted functional test at the desk | single-device programming, Monitor | P2, P3, P4 |
| 4. Pre-pilot | 20 to 50 | one pogo fixture, operator screen, tests proven to fail on seeded faults, first yield Pareto | Mechanical, Harness, fault injection | P7, P8, P13, P17 |
| 5. Pilot | 50 to 500 | released bundle only, labels, protection set last, quarantine and rework records, 2 to 4 slots, backup | nothing unit-specific | P5, P6, P9, P10, P11, P16 |
| 6. Beyond | above about 500 | contract manufacturer with own system; hand over image, limits and test specification | exports | release package and result import |

- Rules worth building in as defaults: no release without a hash match; no serial reuse; every attempt stored; protection step last and only after a pass; a golden good unit **and** a known-bad unit run at the start of each shift; PASS and FAIL differ in colour, text and sound.
- There is a design choice on when to assign the serial. bunnie issues it after passing; programming tools write it during flashing. A workable compromise: use the chip's unique ID or a temporary tracking code from the start, and issue the printed product serial only after a pass.
- Smallest useful first version: P1, P2, P3, P4 (serial and MAC only) and P8 for one STM32 target and one FPGA target, roughly the sum of five M items reduced by narrow scope. P12 can proceed independently.

### Gaps
- No survey data on tools used by small manufacturers was found; SparkFun's own quality-control tutorial could not be opened (403).
- No reliable statistics on error causes; the ranking above is qualitative.
