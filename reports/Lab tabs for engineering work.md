# Connect the Lab's tabs before adding engines

**The answer in short.** The Lab already has strong engines. Its weak point is that they do not feed each other, and that some of them can only be reached from the command line. So the best next work is mostly joining, not inventing. Fix the wrong outputs first: the Pins tab writes MSPM0 pin code for STM32 and nRF boards today. Then build five things. (1) A crash explainer and a watch window that knows variable names. (2) One run history with comparison. (3) One review list that also covers wire currents, test points and KiCad checks. (4) A path from a raw firmware image to a running emulation. (5) One record per physical unit, on which all production work depends. Each tab also gets its own short list below. Efforts and ranking are judgement. No source measured the time saved by any single feature.

*State: 22 December 2026, commit 72097aa9. The Lab has 19 tab buttons. The scan view inside Design is treated here as the 20th, and "Production" as a possible new function.*

**How to read this report**

- **Effort:** S = days, M = one to three weeks, L = more than three weeks, for one developer who knows the code. These are estimates, not measurements.
- **(extract)** means the claim was seen only in a search result or summary. The page itself was not read. Check it before you quote it.
- **(vendor)** means the source sells a product in this field.
- **Codes** such as PIN-1 name one improvement. The priority tables use the same codes.
- Statements about embeddyn come from reading the code, unless "run" is stated. "Not found" means a text search found nothing. It is not proof.

---

## 1. The most valuable moves

| Move | Why it comes early | Codes |
|---|---|---|
| **Make generated output correct** | Wrong pin and clock code costs more time than the tool saves | Section 2, PIN-1, PIN-2 |
| **Answer "why did it crash?" and "what is this value doing?"** | The fault procedure is fixed and documented. The parts for reading variables exist | DBG-1, LOG-1, MON-1 |
| **Keep every run and compare runs** | Five tabs need this. Today there is "no single history" (`docs/SYSTEM_WORKBENCH.md`) | SH-1 |
| **Put all checks in one list** | The rule engine with waivers exists. Several checks only lack data | SH-2, HAR-1, DES-1 |
| **Turn a raw image into an emulated system** | The emulator is strong, but Firmware RE gives it nothing | FRE-1 to FRE-5, EMU-3 |
| **Give each physical unit a record** | No table in the Lab knows a serial number | PRO-1 |

The evidence for the debugging moves is small but it points one way. In a study with 14 programmers, locating the bug was rated as hard as fixing it, or harder, in 30 of 32 forms. A wrong baud rate was fixed by only 21 % of them ([Arafa et al., 2017](https://ar5iv.labs.arxiv.org/html/1704.03397)). In a study of IoT projects, 74 % of the people asked depend on the real device to test and debug ([Makhshari and Mesbah, 2021](https://people.ece.ubc.ca/amesbah/resources/papers/iot-icse21.pdf)).

### Eight shared pieces: build each one once

The research notes proposed several features two to five times under different names. They are merged here.

| Code | Shared piece | Used by | What exists already | Effort |
|---|---|---|---|---|
| **SH-1** | **Run history and comparison.** Every run is stored with project hash, parameters, tool versions and metrics. Two runs can be overlaid. One can be marked as the reference | Design, Monitor, Control, Emulation, Logs | Command-line run store; golden traces in `mechatronics verify`; replay and CSV in the Lab; error measures in `digital_twin/analytics.py` | M |
| **SH-2** | **One findings list.** Embeddyn rules, RouteCore rules, KiCad checks and housing checks. It also counts checks that had **no data** | Design, Harness, Mechanical, Pins, RF/EMC | Rule engine with severities, waivers and CI exit code; RouteCore's own rules | M |
| **SH-3** | **ELF and SVD service.** Address to function and line; variable to address; address to register name | Debug probe, Logs, Monitor, Emulation, Firmware RE | Variable picker in "+ Emulation"; SVD view in the probe tab; SVD reader in the agent kit | M |
| **SH-4** | **One image inspector.** What is in this file, for which chip, is it signed, is it the released one? | FPGA loader, Pins, HDL, Firmware RE | SHA-256; image readers in the FPGA emulator | S to M |
| **SH-5** | **Test files and jobs.** One job list for checks, builds and tests. Results as JUnit | States, UI, HDL, Emulation, Control | Separate commands; `mechatronics verify` | M |
| **SH-6** | **One part record.** Order number, ratings, data sheet, available models and how far they are verified | Catalog, Builder, Design, Harness | Parts store in RouteCore; about 2,000 catalog entries | M |
| **SH-7** | **One report.** HTML page with versions, findings, plots and open points | Design review, RE dossier, EMC log, release | Markdown evidence report | M |
| **SH-8** | **Release bundle and unit record** | Production, Debug probe, FPGA loader, Harness | Two SQLite stores, hashing, artifact links | See PRO-1 and PRO-2 |

A command palette (Ctrl+K) with search over tabs, parts, signals and runs is a ninth, smaller item. A first version is S. No palette was found in the code. Links between tabs already exist in the **Connections** window, but they only open and select.

---

## 2. Fix these defects first

**Update, 22 December 2026:** all 12 defects are fixed in the working tree. Eleven have automated tests; the RF margin colour (10) was checked in the browser. The two OpenOCD command fixes have not been run against a real probe. Of the improvements in Section 4 these are built: DBG-1 and LOG-1 (crash report), LOG-2 (live reading, first error), RF-1 and RF-2 (limit lines, measured spectra), FPG-1 and FPG-2 (image check, start-up doctor), EMU-1 (session console), HDL-1 (lint and the clock-crossing report), SCN-3 (photo check and marking crops), HAR-1, and of FRE-1 the raw images and the comparison of two images by address. STA-1 (saved test sequences, JUnit output, coverage on the drawing) followed on 23 December. Of the first wave, DES-4 (KiCad results) is still open. Of the second wave, SH-1 (run history and comparison) is built for the Lab's runs; the command line's runs are not in it yet. MON-2 (plot tools of the Monitor, with CSV and picture export) is built too, and MON-1 (variable watch by name, with writing) for Renode and OpenOCD; it has not been run against a real probe. FRE-2 (load address and chip candidates, with the marking) and FRE-3 (register names from an SVD file, peripherals used) are built for Cortex-M; the chip candidates come from the chips that Renode describes.

The coordinator's check file was used as the final word for items 1 to 10. Items 11 and 12 were found by the researchers, and their source lines were read again for this report.

| # | Tab | Defect | How it was verified | Fix | Effort |
|---|---|---|---|---|---|
| 1 | Pins | The Zephyr overlay for STM32 and nRF includes `mspm0-pinctrl.h` and uses `MSP_PINMUX(...)`. The target is still marked as buildable | **Run** for one STM32L4 and one nRF52 target | Refuse the output now (S). Then write it per family (PIN-1) | S, then S to M |
| 2 | Pins | The STM32 clock page has no range check. One "generic" tree stands for F4, L4, G4 and H7. It accepts 3200 MHz | Source read by the coordinator. The researcher **ran** the 3200 MHz case | Add limits and a "sketch only" mark (S). Then real trees (PIN-2) | S, then M |
| 3 | Firmware RE | ELF files for RISC-V, x86, x86-64 and PowerPC get no architecture, so no disassembly until the user picks one. ARM, AArch64 and MIPS work | **Run** | Map the missing names | S |
| 4 | Firmware RE | A raw image is disassembled from address 0, so the vector table is shown as instructions. The listing stops at the first bytes that do not decode. **It depends on the image.** A table that happens to decode reaches the code. A table with a word such as `0xFFFFFFFF` does not | **Run** | Skip bad bytes and start at the reset vector | S |
| 5 | Monitor | A time window with more points than the limit loses its **newest** points (`ORDER BY ts LIMIT ?`) | Source read | Take the newest points, or thin them out evenly. Show that data was reduced | S |
| 6 | Logs | Every stderr line is stored as ERROR | Source read | Detect the level from the text | S |
| 7 | Debug probe | The library command `profile 0x00000000 0x00001000` has the wrong arguments. OpenOCD wants `profile seconds filename [start end]` | Source read, **not run** | Correct the command and warn that it can halt the core | S |
| 8 | Debug probe | The default trace command `tpiu config internal uart off 2000000` should be rejected. The output argument is missing. The `external` variant parses | Source read, **not run** | Add the output argument | S |
| 9 | Harness | The Lab sends no current, voltage or fuse to RouteCore. RouteCore accepts these fields and has the rules. No finding can therefore just mean no data | Source read | HAR-1 | S |
| 10 | RF/EMC | "Mask clear" is shown green from 3 dB margin. This is a design choice more than a bug, but it gives false comfort | Source read | Amber below 10 dB (RF-1) | S |
| 11 | Design (board import) | Test points are dropped. References that start with `TP`, and names with `TestPoint`, are classed as not worth a place | Source read (`boardkit/importers.py`, `classify`) | Keep them as test points (DES-2) | S |
| 12 | FPGA loader | The job history lives in memory and is lost at restart | Source read (`gui/server/index.ts`, line 30) | Store it (PRO-1) | S |

Two more points were found but not tested. The TypeScript pin generator probably has the same clock defect as the Python one. RouteCore's `AUTOMATION.md` is older than its code: it lists wire ratings as open, but they are built.

The correct STM32 form is `STM32_PINMUX('A', 9, AF2)` ([Zephyr pin control binding](https://docs.zephyrproject.org/latest/build/dts/api/bindings/pinctrl/st%2Cstm32-pinctrl.html)). For the L4 PLL, Zephyr gives N from 8 to 86 and an output of at most 80 MHz ([Zephyr PLL binding](https://docs.zephyrproject.org/latest/build/dts/api/bindings/clock/st%2Cstm32l4-pll-clock.html)).

---

## 3. One priority order, in waves

P = prototyping, R = reverse engineering, M = production (manufacturing). A capital X means strong use, a small x means some use.

### Wave 0: correct output

All of Section 2. The quick guards for items 1 and 2 come first. The full correction, PIN-1, belongs here too.

### Wave 1: small joins with quick results

| Item | Effort | P | R | M |
|---|---|---|---|---|
| Crash explainer for Cortex-M, shared by probe and logs (DBG-1, LOG-1) | S to M | X | x | x |
| Currents, voltages and fuses into the harness (HAR-1) | S | X | | x |
| Test points kept, with an access check (DES-2) | S to M | X | | X |
| KiCad checks shown in the rule list (DES-4) | S | X | | X |
| One memory image for all formats, and a block map (FRE-1) | S to M | x | X | x |
| Image-to-chip check and start-up doctor for FPGAs (FPG-1, FPG-2) | S to M | X | x | X |
| FCC limit lines, and spectrum import from CSV (RF-1, RF-2) | S | X | | x |
| Saved test sequences and coverage for state machines (STA-1) | S to M | X | | X |
| Console and controls on an emulation session (EMU-1) | S | X | X | |
| Live tail and "first error" in Logs (LOG-2) | S | X | x | x |
| Lint for HDL (HDL-1) | S | X | | |
| Photo check before a board scan (SCN-3) | S | | X | |

### Wave 2: the base for daily work

| Item | Effort | P | R | M |
|---|---|---|---|---|
| Run history and comparison (SH-1) | M | X | X | X |
| Variable watch by name, and plot tools (MON-1, MON-2) | M each | X | X | x |
| Real clock trees, then the pin solver (PIN-2, PIN-3) | M each | X | | x |
| Base address candidates and register names (FRE-2, FRE-3) | M each | | X | |
| Scan correction and guided continuity list (SCN-1, SCN-2) | M, S to M | | X | |
| Review rules for boards (DES-1) | M | X | | X |
| Part record and complete BOM (CAT-1, CAT-2) | M, S to M | X | | X |
| SPICE part wizard (BLD-1) | M | X | x | |
| Plant from a recording, same numbers on the target (CTL-1, CTL-2) | M each | X | x | x |
| Own HDL testbenches (HDL-2) | M | X | | x |
| Real housing in the fit check (MEC-1) | M | X | | X |
| **Unit record in light form**: a number for every board from the first one (PRO-1) | M | X | x | X |

### Wave 3: two branches. Choose by your next real project

| Branch A: reverse engineering | Effort | Branch B: pilot production | Effort |
|---|---|---|---|
| "What is missing" loop for Renode (EMU-3) | M | Release bundle (PRO-2) | M |
| Ghidra as an optional engine (FRE-4) | M to L | Locked programming station with serial number and MAC (PRO-3) | M + M |
| Firmware against board cross-check (FRE-5) | M to L | Operator screen (PRO-4) | M |
| Unknown-cable reader (HAR-2) | M | Test sequencer (PRO-5) | M with OpenHTF |
| State machine from traces (STA-4) | M | Component list, signing checks (PRO-6) | S to M |
| RE dossier from the shared report (SH-7) | S to M | Yield page with uncertainty (PRO-5) | S to M |

If you have no urgent project, take branch B up to PRO-3 first. It is narrow, and the unit record is useful in every other task. If an unknown board is on your bench, take branch A.

### Wave 4: valuable, but later

Live control tuning on hardware, the FPGA logic analyser, return-path checks on PCB copper, boundary scan, splices and branches as real harness objects, a shared timeline with aligned clocks, parallel probes, the fixture generator, and heat hand-over between tabs.

---

## 4. Tab by tab

### Design: strong simulation, thin review

**In place already:** many analyses, Monte Carlo on circuits, a rule check with waivers, reusable groups.
**Holds it back:** it has no electrical pin types. It cannot show what changed between two versions. Tolerance, tuning, golden traces and the evidence report run only on the command line.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| DES-1 | **Review rules:** missing I2C pull-ups, UART TX to TX, floating reset or boot pins, one peripheral used twice, decoupling, debug header | Review before ordering a board | M | Needs pin roles, and boot pin data per MCU |
| DES-2 | **Test-point check:** list power, reset, debug and bus nets without access. Then make a bring-up sheet with expected voltages from the simulation | Bring-up and test design | S to M; sheet and spacing rules M | Pad size and spacing come from your manufacturer |
| DES-3 | **Open a KiCad project folder**, with its firmware, in the Lab. Keep the link and re-import on change | Start from a board you already have | M | The import engine exists on the command line |
| DES-4 | **KiCad ERC and DRC results** beside embeddyn's own. Later a "fabrication pack" button | One review list | S; pack M | KiCad 10 must be installed |
| DES-5 | **Tolerance and tuning forms**, plus a coloured difference view and assembly variants | Choosing 1 % parts; review; regional builds | M each | Follow KiCad's rule: variants share one netlist |

The items in DES-1 follow a firmware engineer's review list ([Interrupt](https://interrupt.nordicsemi.com/blog/schematic-review-checklist)). `kicad-cli` can write check results as JSON and export fabrication data, so own writers are not needed ([KiCad 10 CLI](https://docs.kicad.org/10.0/en/cli/cli.html)). KiCad 10 has design variants with one shared copper and netlist ([KiCad manual](https://docs.kicad.org/10.0/en/eeschema/eeschema.html)).

### Board scan view (in Design): make the draft correctable

**In place already:** three input types and an honest report. On one vector PDF it found pin connections with 87 % precision and 82 % recall. The same pages as a 300 dpi picture gave about 10 %. Only 2 or 3 of 18 visible chip markings were read from photos (`docs/guides/schematic-scan.md`, `pcb-photo.md`).
**Holds it back:** you can type a marking, but no function was found to join, cut or confirm a net.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| SCN-1 | **Correct nets:** join, cut, rename, set pin 1, confirm, undo. Each fact keeps its source | Draft to usable netlist | M | Edits must survive a new scan |
| SCN-2 | **Guided continuity list:** propose the few measurements that remove most doubt. Enter beep or no beep | Manual tracing | S to M | SCN-1 |
| SCN-3 | **Photo check** for blur, glare and size. Show marking crops for quick typing, MCU first | Better first scan | S | None |

More automation is not the best route now. A dedicated schematic-image method reached 84.47 % end-to-end connectivity ([PCBnet](https://arxiv.org/pdf/2608.27923)). The best general vision model reached about 52 % netlist agreement ([SCHetch listing](https://deeplearn.org/arxiv/893507/schetch:-benchmarking-vlms-for-verifiable-pcb-schematic-reconstruction-from-images), extract). A human with a meter must still decide.

### Monitor: from plots to measurement

**In place already:** time, scope, histogram, spectrum and logic views, filters, and data input by HTTP or tagged text lines.
**Holds it back:** channels are typed by hand. No cursors, zoom, trigger or plot export were found. Probe data does not reach this tab. The forked VS Code extension already has live watch, RTT and SWO, so the gap is in the Lab, not in the whole product.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| MON-1 | **Variable watch by name** through the probe or Renode, with write-back and the real sample rate shown | Tuning, sensor checks | M | SH-3; the chip must allow memory reads while running |
| MON-2 | **Plot tools:** zoom, two cursors, trigger with history, channel list, streaming | Every measurement | M | None |
| MON-3 | **RTT and SWO as channels** | Fast signals without a halt | M | RTT must be in the firmware. SWO needs its pin |
| MON-4 | **Import of CSV, VCD and sigrok captures**; export as CSV and MCAP | Joining logic analyser data | M | Call sigrok-cli (GPL) as a separate program |

Polling comes first because it needs no firmware change. Similar tools reach about 1 kHz for one variable ([ST wiki](https://wiki.st.com/stm32mcu/wiki/STM32CubeMonitor:How_to_optimize_acquisition_speed), extract). RTT is much faster: SEGGER gives about 500 kB/s with normal J-Links ([SEGGER](https://www.segger.com/products/debug-probes/j-link/technology/about-real-time-transfer/), vendor). No measured OpenOCD rate for cheap probes was found, so benchmark yours first. The run overlay is SH-1.

### RF/EMC: give the plot a real limit and a real input

**In place already:** antenna start values, S11 with Smith chart, FFT with harmonics, and a custom mask.
**Holds it back:** no built-in limits, no spectrum import, no instrument input. Noise sources are guessed from words in net names.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| RF-1 | **Limit library** with detector, distance, source and date. Amber under 10 dB | Every noise review | S | FCC text is public. CISPR tables are paid: use your own copy |
| RF-2 | **Spectrum from CSV**, then live tinySA and NanoVNA, with before/after overlay | Finding noise with a probe | S (CSV), M (live) | Write an own driver. `tsapython` is GPL-2.0 |
| RF-3 | **Cable emission estimate** from common-mode current and harness length | Choke, shield or shorter cable? | S | An estimate, valid only for electrically short cables |
| RF-4 | **Noise list from project data:** clocks, edge times, currents, matched with measured peaks | Who makes this peak? | S to M | Needs these values in the project |
| RF-5 | **Return-path check** on the board: fast nets that cross a plane gap | Layout review | M for this rule, L for all | Needs copper data from KiCad |

FCC Class B at 3 m allows 100 µV/m from 30 to 88 MHz ([47 CFR 15.109](https://www.law.cornell.edu/cfr/text/47/15.109)). About 8 µA of common-mode current on a 1 m cable can reach that level at 30 MHz ([In Compliance](https://incompliancemag.com/?p=34849), extract; the researcher's formula check agrees). Conducted limits are in [47 CFR 15.107](https://www.law.cornell.edu/cfr/text/47/15.107). The 10 dB margin is common pre-test advice ([TekBox guide](https://cdn.shopify.com/s/files/1/0094/4878/3972/files/AN_spectrum_analyzers_for_EMC_testing.pdf), extract). About half of products are said to fail at the first test ([Military Aerospace](https://www.militaryaerospace.com/home/article/55401066/reducing-emc-qualification-risk-in-aerospace-and-defense-electronics), second-hand figures). The tab must keep the word "pre-compliance".

### Firmware RE: find the start, then the names

**In place already:** many file formats, sections, symbols, strings, hex, listing and SHA-256. A byte compare exists in the code but has no button.
**Holds it back:** no load address, functions, cross-references or register names. HEX and UF2 files are not rebuilt into memory. Nothing flows on to Renode, Pins or the schematic.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| FRE-1 | **One memory image** for all formats, plus a **block map** of code, text, padding and vector tables. Then an address-aware compare | First look; "is this the released version?" | S to M; compare S | None |
| FRE-2 | **Ranked base address and chip candidates** with evidence. Use the chip marking from the scan | First hours on a raw dump | M each | Always let the user confirm |
| FRE-3 | **Register names from SVD** on each fixed register access, and a "peripherals used" table | Reading drivers | M | Vendors have their own SVD terms |
| FRE-4 | **Ghidra as optional engine:** functions, decompiled C, cross-references, function compare, library names | All deeper work | M to L | Apache-2.0. Version 12.2 needs Java 25. Do not bundle it |
| FRE-5 | **Firmware/board cross-check:** pins, buses and I2C addresses in the code against scanned nets | Wrong nets, unknown parts | M to L | FRE-3; start with STM32 |

FRE-2 must show several candidates. On 4,571 real Cortex-M images, the best tool gave a usable base for 2,468, or 54 % ([Li et al., 2026](https://arxiv.org/abs/2609.38872)). Chip identification from memory accesses alone was exact for 15 of 34 images ([Malaschonok, 2026](https://sdiotsec.github.io/accepted_papers/sdiotsec26-final7.pdf)). A readable marking makes this a simple lookup. Java need: [Ghidra 12.2 properties](https://raw.githubusercontent.com/NationalSecurityAgency/ghidra/Ghidra_12.2_build/Ghidra/application.properties). For function compare, [ghidriff](https://github.com/clearbluejar/ghidriff) is GPL-3.0, so run it as a separate process.

### Emulation: show what Renode can already do

**In place already:** session start and stop here. Elsewhere in the Lab: Renode as a schematic part, replay, fault injection and scenario checks. The Renode fork has reverse execution, coverage and profiling in its source.
**Holds it back:** no way to send a command to a session. Raw files always load at 0x0. The fork's best functions have no button.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| EMU-1 | **Console and controls:** pause, reset, load address, GDB port | Bring-up, RE | S | None |
| EMU-2 | **Rewind switch** with ready debugger setup | Who destroyed this value? | S to M | Single-core only. Not for a full co-simulation |
| EMU-3 | **"What is missing" loop:** list unmodelled accesses with register names, rank them, offer a stub, run again. Write each stub down as an assumption | Getting unknown firmware to boot | M | SH-3. Most parts are in the agent kit |
| EMU-4 | **Save as test**, with coverage and a CI file | Regression | M | Robot Framework (Apache-2.0). Line coverage needs debug data |
| EMU-5 | **Compare with real hardware** at named points | Trusting the model | M to L | Timing will differ. Do not compare each instruction |

Rewind takes a snapshot every 200 ms by default ([Antmicro](https://antmicro.com/blog/2025/12/initial-support-for-reverse-execution-in-renode/)). Renode's test runner can save a snapshot of each failed test ([Renode docs](https://renode.readthedocs.io/en/latest/introduction/testing.html)). Together this lets you open a CI failure and step backwards. It was not tested that your built Renode includes these functions.

### Catalog: from simulated part to orderable part

**In place already:** about 2,000 entries with kind, vendor, bus and Renode class. The BOM is in Harness.
**Holds it back:** no column for order number, data sheet, life cycle, stock or price. Parts of an ngspice circuit do not reach the BOM unless they carry a BOM entry.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| CAT-1 | **One part record** (SH-6) with "can I simulate it, order it, place it?" | Choosing parts | M | Base for the next items |
| CAT-2 | **Complete BOM** with circuit parts and a "no part number yet" list | Ordering a prototype | S to M | RouteCore needs Node 22.5. A view without it is useful |
| CAT-3 | **Stock, price and life cycle** with your own API key, off by default. Then rules for obsolete or single-source parts | Part choice, release | M, then S | Check the terms for storing data first |
| CAT-4 | **Alternates, own stock, order files** | Shortages, same-day builds | M, S, S | A person must approve pin compatibility |

DigiKey allows 1,000 requests a day ([DigiKey](https://developer.digikey.com/documentation)). Nexar's free plan stops at 100 matched parts ([Nexar plans](https://nexar.com/compare-plans)), so it is too small for steady use. Other Nexar pages give other limits. A BOM reveals a design: send single part numbers only, and only on request.

### Builder: use the models that makers already publish

**In place already:** pins, parameters, equations, a short test, a private library. The simulator already loads maker SPICE files, and a fitting engine with confidence intervals exists on the command line.
**Holds it back:** the tab accepts only hand-written equations. A part started from the Catalog gets generic behaviour, not that of the real part.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| BLD-1 | **SPICE part wizard:** drop a file, map pins, run a standard test, save | Analogue prototyping | M | Encrypted models do not work. Keep maker files local |
| BLD-2 | **Model card and saved tests:** source, valid range, what is missing, expected points | Trust in shared parts | S to M | None |
| BLD-3 | **Fit to data** from the bench or a data sheet curve | Models that match the real part | M | None |
| BLD-4 | **Tables, hysteresis and delay**; FMU import and export buttons | Regulators, sensors, exchange | S to M | An exported FMU needs Python on the other computer |

KiCad already offers the same flow: choose a file, pick the model, map the pins. It also refuses encrypted models ([KiCad manual](https://docs.kicad.org/10.0/en/eeschema/eeschema.html)). Try about 50 common maker models before you build BLD-1. No figure for the success rate was found.

### Pins: correct first, clever second

**In place already:** conflict checks, a two-way comparison with the Lab schematic, a CSV pin list, SysConfig export and a Zephyr 4.4 database.
**Holds it back:** defects 1 and 2. After that, it has no automatic pin choice, no electrical limits and no custom board folder.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| PIN-1 | **Correct Zephyr output per family**, with one real build test per family | Every STM32 or nRF Zephyr project | S to M | Pin files from the vendor HAL |
| PIN-2 | **Real clock trees and a solver:** "80 MHz core, 48 MHz USB from an 8 MHz crystal" | First bring-up, baud rate errors | M for the first families, L for many | Data work per family |
| PIN-3 | **Pin solver and swap list** | Schematic and PCB routing | M | None |
| PIN-4 | **Electrical checks:** 5 V tolerance, boot pins, current per pin and group | Board review | M | Data sheet values need a person to confirm |
| PIN-5 | **Make a Zephyr board folder**, check it with Zephyr's tools before writing, and add boot partitions | Production firmware | M each | PIN-1, PIN-2. Signing keys stay outside |

TI's SysConfig finds a valid pin assignment by itself ([TI SPRUIB7](https://ti.com/lit/pdf/spruib7)). STM32CubeMX2 shows alternative pins and a difference view of the code ([ST](https://community.st.com/t5/developer-news/introducing-stm32cubemx2-a-new-flavor-of-stm32cubemx-tool/ba-p/885793)). PIN-3 with the existing schematic link would close this loop in one tool. For reverse engineering, a later step can read GPIO and clock registers from a dump and fill the pin plan (M per family).

### HDL: use the tools that are already in the suite

**In place already:** register banks, IP-XACT, one generated testbench, builds for four FPGA families, a wave window, and a small probe over a serial line.
**Holds it back:** no lint, no own testbenches, no formal check in the UI. Timing is one Fmax number. The board probe sees only top-level pins and was never tried on a board.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| HDL-1 | **Lint on save** with Verilator. Then a **clock-crossing report** from the emulator's existing analysis | Bugs that simulation hides | S, then M | Structural check only. It is not a sign-off |
| HDL-2 | **Own testbenches** in SystemVerilog or cocotb, with a test list and JUnit | Debugging, CI | M | cocotb's Python runner is still called experimental |
| HDL-3 | **Timing view** with worst paths, and a stored build history | Timing closure, release | S to M each | Check the fields in the Xilinx fork of nextpnr |
| HDL-4 | **Live registers** from the memory map. Test the probe on two real boards first. A **logic analyser** comes later | Board debugging | M; tests S to M; analyser L | Windows serial support is missing |
| HDL-5 | **Gowin place and route**, then formal checks for register banks | Cheap boards, corner cases | S to M, M | Apicula is MIT |

In a 2024 study, 87 % of FPGA projects had serious bugs escape into production ([Siemens and Wilson](https://verificationacademy.com/topics/planning-measurement-and-analysis/wrg-industry-data-and-trends/2024-siemens-eda-and-wilson-research-group-fpga-functional-verification-trend-report/), vendor). nextpnr already writes the critical paths to its report file ([source](https://sources.debian.org/src/nextpnr/0.9-1/common/kernel/report.cc)). cocotb status: [runner docs](https://docs.cocotb.org/en/stable/runner.html).

### Debug probe: explain, do not only show

**In place already:** probe detection, flash with verify, memory, breakpoints, an SVD view that reads one register at a time, RTT as a network port, a command log.
**Holds it back:** no function names, no crash decoding, no periodic refresh. RTT text is not shown in the page.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| DBG-1 | **"Why did it crash?"**: read fault registers and the stacked frame, explain in words, show the source line | Hard faults | S to M | Cortex-M first. Other cores need own tables |
| DBG-2 | **Live RTT pane** that finds the address from the ELF | Logging without a UART | S to M | Shares its reader with MON-3 |
| DBG-3 | **Peripheral snapshot:** read a whole block and compare with reset values, a good board or Renode | "Why is this peripheral silent?" | S to M | Skip registers that change when read |
| DBG-4 | **Bring-up checklist** with a saved report | New boards, sample checks | M | Read-only steps first |
| DBG-5 | **Crash file** to reopen later, and a stack and heap page | Rare field bugs, RAM budget | M each | Check CrashDebug's licence |

The Cortex-M procedure is public ([Interrupt](https://interrupt.nordicsemi.com/blog/cortex-m-hardfault-debug)). The report must state its certainty. After an "imprecise" fault, the shown address can be behind the real cause.

### FPGA loader: know the file and the job

**In place already:** almost all openFPGALoader options, probe scan, verify, dump, protection, and confirmation before permanent writes.
**Holds it back:** it shows only size and date of a file. A safe update is many manual steps. Status registers are shown as raw text.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| FPG-1 | **Image inspector:** part, design name, date, encryption, hash. Warn if it does not fit the detected chip | Wrong-file mistakes | S for Xilinx, M for others | Reuse the emulator's readers (SH-4) |
| FPG-2 | **Start-up doctor:** say in words why DONE is low | Board bring-up | S | Xilinx first |
| FPG-3 | **Safe flash job:** back up, compare, write, verify, report, restore | Field updates | M | None |
| FPG-4 | **Compare two images** by tile and feature | RE of own units, release check | M | Documented families only. Refuse encrypted files |
| FPG-5 | **Flash map and fallback planner**, tested in emulation | Remote updates | M to L | Read the 7-series guide first. The emulator lacks multiboot |

Do not present an encrypted 7-series image as safe. That encryption was broken in 2020 for an attacker with configuration access ([USENIX Security](https://usenix.org/conference/usenixsecurity20/presentation/ender)). Series programming is part of PRO-3.

### Harness: feed the checks that exist

**In place already:** formboard, cut list, labels, continuity test program, voltage drop, wire capacity, fuse and contact rules, 35 exports.
**Holds it back:** the Lab does not send electrical loads (defect 9). Buses are left out. Test results cannot come back.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| HAR-1 | **Currents, voltages and fuses into the wires**, each with its origin. Show "no data" as its own state | Wire and fuse choice | S | The capacity rule stays an estimate |
| HAR-2 | **Unknown-cable reader:** enter a continuity list, get nets and a drawing. Mark each wire measured or assumed | RE of a machine's cable loom | M | A small matrix tester is optional |
| HAR-3 | **Quote package** as one ZIP, with a list of missing data | Ordering cables | S to M | Name the A-620 class only. Do not copy its text |
| HAR-4 | **Mated-pair check**, pin by pin, and buses with cable limits | Mirrored pinouts, CAN and RS-485 | M each | None |
| HAR-5 | **Seals and strip length**; later splices and branches as real objects | Sealed and branched looms | M, then L | Changes the editor's data model |

A cable shop asks for contact part numbers, strip length, tolerance and a pin-1 view ([NextPCB checklist](https://www.nextpcb.com/blog/cable-assembly-rfq-checklist)). HAR-3 should test for exactly these. Test results per cable go into the unit record (PRO-1).

### Mechanical: check against the real housing

**In place already:** full CAD, KiCad import with a live link, interference and thickness checks, scan comparison, sheet metal, cooling studies.
**Holds it back:** the Lab checks boards against a plain box. Connector positions, heat and cable volume do not cross over. A tolerance chain is missing.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| MEC-1 | **Real housing in the fit check**, results in the shared list | "Does it fit?" before printing | M | SolidCraft must be built locally |
| MEC-2 | **Connector cutout check and generator** | Front panels | M | Needs connector direction and size |
| MEC-3 | **Tolerance chain table**, worst case and statistical | Connectors, buttons, screws | S to M | Reuse the Lab's tolerance engine |
| MEC-4 | **Board change report** on Update Links: what moved? | Board revision B in housing A | S to M | None |
| MEC-5 | **Guided scan-to-part path** with a deviation report | Copying a broken part | S to M | A comparison, not a conformity proof |

A simple chain shows why MEC-3 matters. Board ±0.5, connector ±0.25 and cutout ±0.5 mm add up to 1.25 mm in the worst case ([EE notebook](https://applied-ee.github.io/ee-notebook/docs/design-development/pcb-layout-and-physical-integration/mechanical-constraints)). The statistical value is 0.75 mm (own calculation). Later, losses per part can go to the heat study (M). That study has no radiation, so sealed boxes read too hot.

### States: turn a simulation into a test

**In place already:** drawing, structure checks, simulation, code in ten languages, live view and a heat map with transition counts.
**Holds it back:** a run leaves no pass or fail record.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| STA-1 | **Saved test sequences** with JUnit output, and **coverage colours** on the drawing | Regression, review | S to M, S | A heat map alone is not test coverage |
| STA-2 | **Same test on simulator, C code and emulated target** | Trust in the code | M | Arm compiler, Renode |
| STA-3 | **Generated paths and safety questions:** "can A be active while B is on?" | Interlocks, fault handling | M each | Limit the search and report what was not reached |
| STA-4 | **Draft machine from recorded traces** | RE of old devices | M | AALpy is MIT. It shows only recorded behaviour |
| STA-5 | **Requirement numbers** on states, linked to tests | Release evidence | S to M | STA-1 |

itemis CREATE shows a good model for coverage: it colours the chart after each test ([itemis](https://www.itemis.com/en/yakindu/state-machine/documentation/sctunit_sctunit_coverage)). For STA-4 use recorded traces, not active questions to the device. One printer controller needed about 60 million queries ([Radboud University](https://www.mbsd.cs.ru.nl/publications/papers/fvaan/ESM/)). [AALpy](https://github.com/DES-Lab/AALpy) supports recorded traces.

### UI: prove that the screen still works

**In place already:** design, drawing by LVGL on the PC, build, run in Renode, flash and static RAM size, a contrast check.
**Holds it back:** no reference pictures, no memory peak, no frame time from a real board.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| UI-1 | **Screen tests:** record touches, compare pictures, approve changes | Safe changes | M | LVGL version must match |
| UI-2 | **Budget panel** with limits for flash, RAM, heap peak and stack | Choosing MCU and display | S to M | Heap peak needs a test build |
| UI-3 | **Frame time:** estimate from the SPI clock, then measure on the board | Avoiding a slow screen | S, then M | Renode time is not frame time |
| UI-4 | **Translations on the device** with longest-text check and small fonts | Several countries | M | Check font licences |
| UI-5 | **Widgets bound to signals**, and an operator-screen check | Service panels | M to L; check S | Call it guidance, not ISA-101 compliance |

LVGL's open test module already compares screenshots ([LVGL docs](https://lvgl.io/docs/open/debugging/test.mdx)). LVGL Pro is therefore not needed. It costs $3,990 per developer seat and year ([LVGL pricing](https://lvgl.io/pro/pricing)).

### LEDs: add voltage to the current estimate

**In place already:** 24 effects, matrix wiring, current estimate with limiter, diffuser mechanics, sketch export.
**Holds it back:** it does not know the voltage along the chain. No WLED export or colour correction was found.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| LED-1 | **Voltage along the chain**, with proposed feed points and fuses | Strip and matrix power design | M | Strip resistance must be measured or taken from a data sheet |
| LED-2 | **Supply sheet:** peak, average and worst case for the whole show | Supply and wire choice | S | Later link to Harness |
| LED-3 | **Timing check:** refresh time, RAM, blocked interrupts | Long chains on small MCUs | S | Data per LED type |
| LED-4 | **WLED export**, starting with `ledmap.json` | Trying a show on real LEDs | S, presets M | WLED is EUPL. Do not copy its effect code |
| LED-5 | **Status-light designer** linked to States; gamma and white balance | Product indicators, even walls | M; S | States must also differ without colour |

Adafruit advises that each pixel is within 1 m of a power connection, and gives up to 60 mA per pixel at full white ([Adafruit](https://learn.adafruit.com/adafruit-neopixel-uberguide/powering-neopixels)). A simple test for LED-1: feeding a uniform chain from both ends cuts the largest drop to a quarter. The map format is public ([WLED](https://kno.wled.ge/advanced/mapping/)).

### Control: connect the design to a real machine

**In place already:** PID, LQR, LQI, pole placement, Kalman filter, margins, motor presets and code in three languages. Fitting and tuning exist on the command line.
**Holds it back:** no route from recorded data to a plant in the tab. No proof that the generated code gives the same numbers on the target.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| CTL-1 | **Plant from a recording:** load CSV, fit, check on a second segment | Unknown machine or actuator | M | None |
| CTL-2 | **Same numbers on the target:** run the design's step test on the PC and in Renode | Proof before flashing | M | Not an execution-time measurement |
| CTL-3 | **Measured Bode over calculated Bode** from CSV. A chirp block for firmware comes later | Finding resonances | S, then M | Live runs on hardware are L |
| CTL-4 | **Implementation check:** word length, delay, jitter. Then fixed-point code | Cheap MCU choice | M + M | None |
| CTL-5 | **Tuning log with rollback**, on top of SH-1 | Bench tuning | S in simulation, M on hardware | Limits must be in the firmware |

TI's tool measures the loop on the running MCU and saves CSV, which fits CTL-3 ([TI SFRA](https://www.ti.com/document-viewer/lit/html/SPRUIK4A/introduction-spruik46004)). A motor start-up wizard is useful later. It can start offline with uploaded logs (M). With real drives it is L.

### Logs: from list to diagnosis

**In place already:** filter by session, level, source and text; CSV export.
**Holds it back:** manual refresh, wrong error levels (defect 6), no link from an address to source code.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| LOG-1 | **Address decoding:** turn addresses in a line into function, file and line. Recognise crash dumps | Crash triage from a serial log | S to M | SH-3; same decoder as DBG-1 |
| LOG-2 | **Live tail**, correct levels, bookmarks, "first error", compare two logs | Daily use | S | None |
| LOG-3 | **Jump between log line and plot time.** The full timeline with bus frames comes later | Cause and effect | S to M; full L | Clocks must be aligned |
| LOG-4 | **Perfetto export**, and decoding of compact logs (defmt, Zephyr) | RTOS timing | S to M, M | Needs the matching ELF |

Show which clock is used. OpenOCD polls RTT every 100 ms by default ([cortex-debug wiki](https://github.com/Marus/cortex-debug/wiki/SEGGER-RTT-support), extract). Arrival time is therefore too coarse to order fast events. Perfetto can take a trace from a page without an upload to a server ([Perfetto](https://perfetto.dev/docs/visualization/deep-linking-to-perfetto-ui)).

### Settings: make a project repeatable

**In place already:** folders, defaults, seven tool paths, downloads. `mechatronics doctor` reports which tools are found.
**Holds it back:** settings belong to one computer. Tool versions are not checked against the project.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| SET-1 | **Project check:** needed tools and versions; found, wrong or missing; same check on the command line | New computer, CI, old project | M | Extends `doctor` |
| SET-2 | **Tool versions stored with each run** | "Why did the result change?" | S | SH-1 |
| SET-3 | **Three clear levels:** default, this computer, this project | Team set-up | M | No secrets in exports |
| SET-4 | **Bench profile:** names for probes and ports, limits, writes off by default. Station name and number ranges for production | Shared bench, pilot run | M | PRO-3 |

### Production: a new function, not another engine

**In place already:** single-device programming, hashing, two databases, a BOM, a reader for bare-board test data (IPC-D-356), fault injection and a safety gate for outputs.
**Holds it back:** nothing knows an individual unit. No real instrument driver was found. With one access token, an operator could also change the firmware.

| Code | Improvement | Task it speeds up | Effort | Main limit |
|---|---|---|---|---|
| PRO-1 | **Unit record:** serial number, lot, image hash, test results, rework. Every attempt is kept. It also holds cable tests and FPGA jobs | "What is in unit 0137?" | M | SQLite, plus plain JSON and CSV export |
| PRO-2 | **Release bundle:** board revision, BOM, firmware, bitstream, harness, tests, tool versions, each by hash; approved or withdrawn | Stops wrong builds | M | Signature method is open |
| PRO-3 | **Locked station:** check chip, program, verify, write serial and MAC, protect last | Series programming | M + M | Protection can be permanent. Ask before use |
| PRO-4 | **Operator screen:** scan, start, large PASS or FAIL with sound, next action | One person without training | M | Needs an operator role |
| PRO-5 | **Test sequence** with limits and instruments, rehearsed in emulation. Then a yield page | End-of-line test | M with OpenHTF, L from scratch; yield S to M | Use OpenHTF as an option |
| PRO-6 | **Component list** import and signing checks | Security duties, field defects | S to M | Keys never in the project |

[OpenHTF](https://pypi.org/project/openhtf/) fits best: Python, Apache licence, with measurements and limits built in. Release 1.6.3 is from October 2026. A field report shows why PRO-4 needs a clear signal: an unclear status light let failed units through ([bunnie Huang, 2018](https://www.bunniestudios.com/blog/2018/exclave-hardware-testing-in-mass-production-made-easier/)).

Show process capability (Cpk) only with its uncertainty. NIST wants about 50 values at least ([NIST](https://www.itl.nist.gov/div898/handbook/pmc/section1/pmc16.htm)). With 30 units and a measured Cpk of 1.33, the 95 % range is about 0.97 to 1.69 (calculated from the NIST formula). A small pilot run cannot prove 1.33.

**EU Cyber Resilience Act.** Two dates are confirmed on Commission pages. Reporting of actively exploited vulnerabilities and severe incidents applies since 11 September 2026 ([Commission, reporting](https://digital-strategy.ec.europa.eu/en/policies/cra-reporting)). The main obligations apply from 11 December 2027 ([Commission, CRA](https://digital-strategy.ec.europa.eu/en/policies/cyber-resilience-act)). These two pages do **not** say that reporting covers products already on the market. That comes from Article 69(3), read on an [unofficial copy of the law](https://www.european-cyber-resilience-act.com/Cyber_Resilience_Act_Article_69.html). The wording there is clear, but the site is private and the official text did not load. Treat it as likely, and check it in the Official Journal. PRO-1, PRO-2 and PRO-6 help you answer "which units contain this library?". They do not make a product compliant.

---

## 5. Three workflows, and what is missing at each step

### A. Prototype

| Step | Lab today | Missing |
|---|---|---|
| 1. Choose parts | Catalog, private library | Order data and models in one record (CAT-1, BLD-1) |
| 2. Design and simulate | Design, Builder, Control, States | Tolerance form, plant from data (DES-5, CTL-1) |
| 3. Plan pins and clocks | Pins, comparison with the schematic | **Correct STM32 and nRF output**, limits, solver (PIN-1 to PIN-3) |
| 4. Firmware before hardware | Renode in the schematic, UI, LEDs | Rewind, saved tests, code equality (EMU-2, EMU-4, CTL-2) |
| 5. Review before ordering | Rule check with waivers | Pull-ups, test points, KiCad checks, wire loads, housing (DES-1, DES-2, DES-4, HAR-1, MEC-1) |
| 6. Order | BOM and harness tables | Complete BOM, quote package (CAT-2, HAR-3) |
| 7. Bring-up | Probe, FPGA loader | Checklist, crash explainer, start-up doctor (DBG-4, DBG-1, FPG-2) |
| 8. Tune and compare | Monitor, Control | Variable watch, run comparison, tuning log (MON-1, SH-1, CTL-5) |
| 9. First EMC look | FFT and mask | Limits, analyser import, cable estimate (RF-1 to RF-3) |

### B. Unknown board to emulated system

Work only on units you own or are allowed to analyse. If the chip is read-protected, stop and ask the owner or maker for the image.

| Step | Lab today | Missing |
|---|---|---|
| 1. Collect documents | Reads Gerber, IPC-D-356, PDF | A dossier that keeps each source (SH-7) |
| 2. Photograph and scan | Photo and schematic scan | Photo check, quick marking entry (SCN-3) |
| 3. Settle the nets | Overlay only | Net correction, guided continuity, cable reader (SCN-1, SCN-2, HAR-2) |
| 4. Read the image | Debug probe, `flashdump.py`; loader dump for FPGAs | Read twice and compare hashes in one step; one image model (FRE-1) |
| 5. Find base and chip | You type both | Ranked candidates (FRE-2) |
| 6. Understand | Strings and listing | Register names, Ghidra, state machine from traces (FRE-3, FRE-4, STA-4) |
| 7. Check firmware against board | Pins compares schematic and plan only | Cross-check (FRE-5) |
| 8. Emulate | "+ Emulation", agent kit | "What is missing" loop (EMU-3) |
| 9. Validate | Trace compare tool | Comparison with the real device (EMU-5) |
| 10. Document | By hand | One dossier. The test: another engineer can rebuild the emulation from it |

Do steps 3 and 6 in parallel. Step 7 then shows errors on both sides at low cost. No other tool was found that does step 7, but the search was limited.

### C. Pilot run of 10 to 500 units

The unit ranges are judgement. No source gave them.

| Step | Lab today | Missing |
|---|---|---|
| 1. Make the board testable | Board import and rules | Test-point check (DES-2) |
| 2. Freeze a release | Hashes, BOM | Release bundle, revision match of board, harness and housing (PRO-2) |
| 3. Engineering batch, 10 to 20 | One device at a time | Unit record, locked recipe, serial and MAC (PRO-1, PRO-3) |
| 4. Prove the test | Fault injection in emulation | Sequence, rehearsal with a known-bad unit (PRO-5) |
| 5. Fixture | CAD and harness editor | Fixture generator from pad data (M, after DES-2) |
| 6. Run 50 to 500 | Nothing per unit | Operator screen, labels, quarantine and rework (PRO-4, PRO-1) |
| 7. Learn from results | Histogram, simulated yield | Real yield next to the predicted spread (PRO-5) |
| 8. After delivery | Hash of a dump | "Which units have this component?" (PRO-6) |
| 9. Above about 500 | Exports | Hand over image, limits and test plan to a manufacturer |

Use the chip's own ID or a temporary code during the test. Give the printed serial number only after a pass. In this range, wrong settings and handling probably cost more than programming time. So build the locked recipe before parallel probes. This is judgement, not a measured result.

---

## 6. What not to build

| Do not build | Why |
|---|---|
| Own ODB++ or IPC-2581 writer, or a PCB editor | `kicad-cli` already exports both formats |
| Own decompiler; bundled Ghidra, EMBA or FACT | Very high cost. EMBA mainly targets Linux firmware |
| Automatic fuzzing or fully automatic emulation as an early feature | Only 34.5 % of real Cortex-M images could be fuzzed by any of 24 tools ([Li et al.](https://arxiv.org/abs/2609.38872)) |
| Netlists from AI alone; own X-ray CT software | Agreement is too low. CT was shown on very few boards ([Phoulady et al.](https://doi.org/10.1038/s41598-024-84635-2)) |
| AI that writes findings into a project by itself | In a study of 48 people, three reported a bug that did not exist, suggested by the AI ([Basque et al., 2026](https://www.ndss-symposium.org/wp-content/uploads/2026-f380-paper.pdf)). Keep suggestions marked until a person or a run confirms them |
| Own devicetree editor | VS Code extensions do this. Check and generate only |
| Live link to KiCad's schematic editor, or IDX exchange, now | The schematic interface comes with KiCad 11 ([KiCad docs](https://dev-docs.kicad.org/en/apis-and-binding/ipc-api/for-addon-developers/)). KiCad's IDX work is unfinished ([FOSDEM 2026](https://archive.fosdem.org/2026/events/attachments/UHBKS8-ecad-mcad-collaboration-idx/slides/267267/20260201-_awxjivw.pdf)) |
| Automotive harness formats (KBL, VEC), 150 % variants | Large work for few users. Build on request |
| ETM trace, FPGA fuse programming, bitstream decryption | Special hardware, permanent damage, or legal risk |
| Factory execution system, fleet cloud, imitation of a secure programmer | Another product. A counter in a local database does not protect against an untrusted factory |
| Machine-learning control tuner that acts directly on hardware | First build the recording, the limits in firmware, and the rollback |

**Licence rule.** embeddyn is Apache-2.0. Do not copy GPL, AGPL, EUPL or share-alike code into it. Examples are ghidriff, the Viveris boundary scanner, WLED effects and the [OpenFixture](https://github.com/tinylabs/openfixture) design (CC BY-SA). Run such tools as separate programs that the user installs, or write the small part yourself. This is not legal advice.

---

## 7. Limits of the evidence

- **Efforts and ranking are judgement.** They come from reading the code, not from prototypes or project history.
- **No source measured time saved per feature.** No controlled study was found for fault decoders, live watch, rule checks, variants, harness checks or station software. The debugging studies are small, old or about software only.
- **There are no interviews and no usage data** from users of embeddyn. A few days of notes on your own work may change the order more than another search.
- **Little was run.** Defects 1, 3 and 4 were run, and the 3200 MHz case of defect 2. The rest comes from reading. No probe, board or instrument was used. The two OpenOCD defects should be tried once before you fix them.
- **Many web pages were read through a summary tool.** Check exact numbers at the link. Claims marked "(extract)" are weaker still.
- **Vendor sources have an interest.** This applies to Siemens, SEGGER and the EMC and cable companies.
- **Numbers from research do not transfer directly.** The firmware studies cover Cortex-M only. No similar data was found for dsPIC, C2000, AVR or DSP56300.
- **Open legal points:** API terms for part data, SVD redistribution, maker SPICE licences, CISPR and A-620 texts, the official CRA wording, and the radio security rules (EN 18031).

**Measure these before you decide:** the read rate of your own probes through OpenOCD, the share of 50 maker SPICE models that load unchanged, and the hit rate of base-address search on firmware that you built yourself. Each test is small, and each can move an item up or down a wave.

---

*Sources in the repository: `research_notes/Lab tabs for engineering work/` (seven notes and `verified_by_coordinator.md`). Each note gives file paths and further links.*
