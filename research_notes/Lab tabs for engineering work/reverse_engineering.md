# Reverse engineering in the Lab: Firmware RE tab and Scan view

State: 22 December 2026. Scope: lawful analysis of own, legacy or authorised products (repair, documentation, interoperability, security review).

How to read this: "Repo" citations are file paths in this checkout, read or executed on this date. "(abstract)" or "(search summary)" marks a source whose full text was not read. "(vendor)" and "(self-reported)" mark claims without independent evaluation. Items under Inferences are my judgement, including all effort sizes (S = days, M = 1-3 weeks, L = more than a month, for one developer; not measured).

## A. What does embeddyn have today?

### Takeaway
The Lab has a sound container/triage viewer, a strong board-file reader, an honest photo reader, and a powerful emulator. They are not connected: Firmware RE recovers no base address, functions, cross-references or peripheral names, and nothing flows from it to Renode, the schematic or Pins. Several existing parts (byte compare, SVD parsing, SFR coverage, trace compare) are already written but not reachable from the tab.

### Cited Findings
**Firmware RE**
- Formats: ELF, TI COFF, UF2, Intel HEX, S-record and PE detection, raw. Six tabs: Summary, Sections, Symbols, Strings, Disassembly, Hex — Repo: `docs/reference/lab.md` ("Firmware RE workspace"), `embeddyn/local/firmware.py`
- Limits: first 500 strings; first 64 KiB per section and 2,000 instructions; first 512 bytes of hex — Repo: `docs/reference/lab.md`, `embeddyn/local/firmware.py`
- "The analyzer does not infer a load address automatically" — Repo: `docs/REVERSE_ENGINEERING.md`. Raw images are disassembled at address 0 (`analyze_raw`) — Repo: `embeddyn/local/firmware.py`
- The user must choose the architecture for a raw image — Repo: `docs/reference/lab.md`
- Vector table check: only words 0 and 1 at offset 0, with loose plausibility ranges — Repo: `embeddyn/local/firmware.py` (`detect_vector_table`)
- Entropy is one number for the file plus one per ELF section; there is no entropy map along a raw file — Repo: `embeddyn/local/firmware.py`
- Findings are seven substring searches, first hit only, plus high entropy — Repo: `embeddyn/local/firmware.py` (`security_findings`)
- A byte-range `compare()` exists and has a test, but I found no caller in the Lab or Studio code — Repo: `embeddyn/local/firmware.py`, `tests/local/test_firmware.py`
- Intel HEX and UF2 are reported as address ranges and records only; the payload is not rebuilt into a memory image or disassembled — Repo: `embeddyn/local/firmware.py` (`analyze_intel_hex`, `analyze_uf2`)
- DSP56300 has its own disassembler, bit-exact reassembler, tracing lister and C translator (command line only) — Repo: `docs/REVERSE_ENGINEERING.md`, `embeddyn/local/dsp56300`
- No reference to Ghidra, rizin, radare2, angr, binwalk, unblob, FLIRT, BinDiff or SBOM found in the Python, JS, TOML or docs I searched (docs/chats and vendored files excluded) — Repo: grep over `embeddyn`, `docs`, `agents`, `pyproject.toml`

**Defects found by executing the current code** (small calls to `embeddyn/local/firmware.py`, nothing changed)
- `infer_architecture()` returns nothing for pyelftools' names `EM_RISCV`, `EM_386`, `EM_X86_64` and `EM_PPC`; only ARM, AArch64 and MIPS matched. So those ELFs get no disassembly unless the user picks an architecture, although the docs say "An ELF names its own machine" — Repo: `embeddyn/local/firmware.py`, `docs/reference/lab.md`
- Disassembly stops at the first undecodable bytes (Capstone without skip-data). A synthetic Cortex-M raw image with a normal vector table and erased vectors gave 4 instructions, all of them vector-table words, and never reached the code — Repo: `embeddyn/local/firmware.py` (`disassemble`)

**Neighbouring parts that can be reused**
- The `mcu-emu` MCP kit already has: SFR maps from headers, linker scripts or CMSIS-SVD, vector extraction, SFR coverage of a Renode platform, HEX to images, headless Renode runs with stimuli, PC hot spots, trace comparison, peripheral skeletons — Repo: `embeddyn/agents/mcu_emu/tools.py`, `docs/guides/agent-kit-mcu-emulation.md`
- `flashdump.py` wraps a raw Cortex-M dump in a loadable ELF, but the base is typed by hand — Repo: `embeddyn/mechatronics/flashdump.py`
- SVD files are passed to cortex-debug launch configurations, not to Firmware RE — Repo: `embeddyn/mechatronics/emusetup.py`, `embeddyn/mechatronics/stm32debug.py`
- "+ Emulation" makes a schematic part from a Renode platform plus firmware, with pins, ELF variables and UART consoles — Repo: `docs/reference/lab.md` ("Renode emulations of your own")
- The bundled Renode source has `ApplySVD`, `Tag`, `SilenceRange`, `LogPeripheralAccess`, `LogAllPeripheralsAccess` and `AddWatchpointHook` — Repo: `externals/renode/src/Infrastructure/src/Emulator/Main/Peripherals/Bus/SystemBus.cs`
- Pins compares schematic pins against a pin plan, with states such as agrees / not planned / taken — Repo: `docs/reference/lab.md` ("The schematic's pins and the pin plan")
- The board importer already checks firmware driver sources against the board; this needs source code, not a binary — Repo: `embeddyn/mechatronics/importer/analysis.py` (`scan_firmware_drivers`, `check_firmware_against_board`)

**Scan view**
- Three modes: schematic (PDF or picture), board photos, manufacturing files. Overlay, parts and nets lists, a score against a known KiCad netlist, and "Import as an emulated board" — Repo: `docs/reference/lab.md` ("Scan view"), `embeddyn/mechatronics/gui/scanview.py`
- Vector PDF schematic, 86 parts: 87 % precision / 82 % recall of pin connections, 66 of 80 nets identical. The same pages as 300 dpi black-and-white PNG: 9 % / 10 %, 2 of 80 nets — Repo: `docs/guides/schematic-scan.md`
- Photos of a real two-layer board: 132 parts, 67 nets, bottom fitted to top within 0.4 mm. Markings are the weak point: 2-3 of 18 visible markings read; of 7 confident readings about 4 were right — Repo: `docs/guides/pcb-photo.md`
- The photo doc gives no measured net accuracy for that real board — Repo: `docs/guides/pcb-photo.md`
- Manufacturing files: Gerber X2 or IPC-D-356 give exact pins and nets, else nets are traced from copper; inner layers need their own Gerbers — Repo: `docs/guides/pcb-files.md`
- A marking can be typed in and teaches the character reader for that board. I found no function to confirm, cut or join nets, nor to enter continuity measurements — Repo: `docs/guides/pcb-photo.md`, `docs/reference/lab.md`

**Roadmap overlap**
- Open there: `mechatronics doctor`, comparison of several runs, a binding-file editor, Renode checkpoints. No item covers firmware analysis or scan correction — Repo: `docs/project/roadmap.md`

### Inferences
- The largest gain comes from connecting existing parts, not from a new disassembler.
- The two defects should be fixed first; they make the tab look empty on ordinary inputs.

### Gaps
- I did not run the Lab UI. "Not found" above means not found by reading the docs and searching the code.

## B. Which analysis tools save the most time on bare-metal firmware, and which can be integrated locally?

### Takeaway
Use Ghidra headless/PyGhidra as an optional external engine (Apache-2.0): functions, decompiled C, cross-references, BSim, version tracking. Add small native steps (memory image, base, SVD) in embeddyn itself. Linux-oriented firmware suites (EMBA, FACT) are a poor fit for monolithic images; keep them as optional external links.

### Cited Findings
**Ghidra**
- Current release is 12.2 (22 October 2026), after 12.1 (May 2026) and 12.0.4 (March 2026) — [Ghidra releases](https://github.com/NationalSecurityAgency/ghidra/releases)
- Licence Apache-2.0 — [repo](https://github.com/NationalSecurityAgency/ghidra)
- 12.0: PyGhidra 3.0.0 adds Python helpers for opening projects, getting programs and running scripts; the older `open_program()`/`run_script` are deprecated (search summary) — [What's New 12.0](https://ghidradocs.com/12.0_PUBLIC/docs/WhatsNew.html)
- 12.1: needs JDK 21 or later; Jython is now an optional extension; many ARM instructions added; decompiler shows bitfield names; DWARF debuginfod support — [What's New 12.1](https://ghidradocs.com/12.1_PUBLIC/docs/WhatsNew.html)
- 12.2 requires Java 25 — [application.properties, 12.2 tag](https://raw.githubusercontent.com/NationalSecurityAgency/ghidra/Ghidra_12.2_build/Ghidra/application.properties)
- BSim compares functions by decompiler-derived feature vectors. Stated uses: finding statically linked libraries, comparing versions 1 and 2, finding open-source functions. It tolerates compiler, architecture and small source differences; constants, register names and data types are deliberately excluded — [BSim introduction](https://ghidra.re/ghidra_docs/GhidraClass/BSim/BSimTutorial_Intro.html)
- BSim's H2 backend is a local file, but not meant for large collections or several users — [BSim introduction](https://ghidra.re/ghidra_docs/GhidraClass/BSim/BSimTutorial_Intro.html)
- A newer Ghidra version does not always give better results; a study of its releases advises caution when upgrading — [BAR 2025](https://www.ndss-symposium.org/wp-content/uploads/bar2025-final3.pdf) (abstract)

**SVD loaders**
- SVD-Loader-Ghidra: GPL-3.0, last push February 2024 — [repo](https://github.com/leveldown-security/SVD-Loader-Ghidra). It bundles a Jython port of cmsis-svd (search summary) — [repo](https://github.com/leveldown-security/svd-loader-ghidra)
- GhidraSVD is an actively maintained rewrite (push December 2026); GitHub detects no licence — [repo](https://github.com/antoniovazquezblanco/GhidraSVD)
- cmsis-svd-data: a collection of vendor SVDs, repository licence Apache-2.0, last push January 2025 — [repo](https://github.com/cmsis-svd/cmsis-svd-data)

**Binary Ninja (commercial)**
- Firmware Ninja (Ultimate edition only): entropy map with code/data/padding regions, "memory insights" (accesses to MMIO), reference trees filtered by written value, board descriptions with automatic board identification, SVD loading — [Firmware Ninja guide](https://docs.binary.ninja/guide/firmwareninja.html) (vendor)
- Base address detection (BASE) is in all editions; Ultimate is reported at about $3,499 by a third party (search summary) — [Binary Ninja, firmware tag](https://binary.ninja/tag/firmware), [price guide](https://buttondown.com/devirt/archive/reverse-engineering-software/)

**Licences and activity of open tools** (GitHub API, 22 December 2026)

| Tool | Licence | Last push | Fit for this use |
|---|---|---|---|
| [unblob](https://github.com/onekey-sec/unblob) | MIT | Dec 2026 | unpack update containers first |
| [binwalk v3](https://github.com/ReFirmLabs/binwalk) | MIT | Aug 2026 | same, Rust |
| [rizin](https://github.com/rizinorg/rizin) | LGPL-3.0 | Dec 2026 | light alternative engine |
| [angr](https://github.com/angr/angr) | BSD-2-Clause | Dec 2026 | targeted symbolic questions |
| [binbloom](https://github.com/quarkslab/binbloom) | Apache-2.0 | Jun 2024 | base address |
| [rbasefind](https://github.com/sgayou/rbasefind) | MIT | Sep 2020 (old) | base address |
| [ghidriff](https://github.com/clearbluejar/ghidriff) | GPL-3.0 | Dec 2026 | version diff, separate process |
| [BinDiff](https://github.com/google/bindiff) | Apache-2.0 | Dec 2026 | version diff |
| [Diaphora](https://github.com/joxeankoret/diaphora) | AGPL-3.0 | Nov 2026 | IDA based |
| [Polypyus](https://github.com/seemoo-lab/polypyus) | GPL-3.0 | Apr 2023 (old) | raw-binary function matching |
| [capa](https://github.com/mandiant/capa) | Apache-2.0 | Dec 2026 | capability rules; bare-metal fit not checked |
| [cwe_checker](https://github.com/fkie-cad/cwe_checker) | LGPL-3.0 | Sep 2026 | weakness patterns, runs on Ghidra |
| [cve-bin-tool](https://github.com/ossf/cve-bin-tool) | GPL-3.0 | Dec 2026 | version strings to CVEs |
| [EMBA](https://github.com/e-m-b-a/emba) | GPL-3.0 | Dec 2026 | Linux firmware |
| [FACT](https://github.com/fkie-cad/FACT_core) | GPL-3.0 | Dec 2026 | corpus management |
| [pyghidra-mcp](https://github.com/clearbluejar/pyghidra-mcp) | Apache-2.0 | Dec 2026 | headless Ghidra for agents |
| [GhidraMCP](https://github.com/LaurieWired/GhidraMCP) | Apache-2.0 | Oct 2026 | the same through the GUI |

- radare2's licence is not detected by GitHub ("NOASSERTION"); check per file — [repo](https://github.com/radareorg/radare2)
- EMBA 1.5.1 uses binwalk v3 as first extractor and unblob where that fails; a third party suggests 8+ cores and 16 GB RAM (search summary) — [EMBA release](https://www.sourceforge.net/projects/emba.mirror/files/v1.5.1-rise-from-the-dead), [Eclypsium](https://eclypsium.com/blog/exploring-emba-unraveling-firmware-security-with-confidence/)

**Closest existing design to copy ideas from**
- ripcord (MIT, 3 stars): one command from an opaque Cortex-M binary to a queryable fact base. It identifies ISA, base and chip, extracts with headless Ghidra, resolves registers with SVD, fingerprints libraries and records a Renode MMIO trace. Principle: a claim about code is accepted only after execution confirms it — [ripcord](https://github.com/DavidClawson/ripcord) (self-reported, single author)

### Inferences
- embeddyn is Apache-2.0 (`LICENSE`), so do not copy GPL/AGPL code in. Run such tools as separate, user-installed processes, or write the small part natively. The SVD step is small enough to write natively, since `_parse_svd` already exists in `embeddyn/agents/mcu_emu/tools.py`. This is not legal advice.
- Time saved, my ranking: (1) correct memory image and base, because everything else fails without it; (2) register names on every MMIO access; (3) library/RTOS function names; (4) decompiled C with cross-references; (5) diff against a known version. I found no study that measures these against each other.
- Ghidra should be detected like other external tools (path setting, version check, clear message), never bundled: large, needs its own JDK. Pin the version per analysis and store it in the report.

### Gaps
- No independent benchmark compares Ghidra, IDA, Binary Ninja and rizin on current bare-metal firmware in the sources I found.
- IDA's price, licence terms and FLIRT coverage for embedded libraries were not researched.

## C. How are base address, processor, vector table, RTOS, peripherals, bootloader split and protocols recovered, and how well?

### Takeaway
Pointer voting finds the base often but not reliably: the best research tool produced a usable result for 54 % of 4,571 real images. Chip identification from memory accesses is weaker (44 % exact, 59 % in the top three). So the Lab should show ranked candidates with evidence and let the user confirm, helped by facts it alone has: the chip marking from the board scan.

### Cited Findings
**Base address**
- A 2026 systematic study ran three tools on 4,571 deduplicated real Cortex-M images. A result "passed" if more than 10 unique instructions ran in Ghidra's emulator, which the authors say does not prove correctness. FirmXRay 2,468 passed (54 %), 2,084 failed, 19 without output; rbasefind 1,227 (27 %); FirmLine 391 (9 %) — [Li et al., SoK, to appear at NDSS 2027](https://arxiv.org/abs/2609.38872) (percentages are mine)
- Causes of failure: each tool uses few kinds of evidence; duplicate vector entries dominate the vote; near-ties are resolved arbitrarily; the vector table is assumed to be at the start of the file although vendors put headers or update metadata before it — [SoK](https://arxiv.org/abs/2609.38872)
- Example: 48 of 57 vectors pointed to one default handler, giving a wrong base of 0x8A0C instead of 0x1000 — [SoK](https://arxiv.org/abs/2609.38872)
- Its recommendation: combine general and chip-specific heuristics, and state the uncertainty explicitly so later stages can reject a candidate — [SoK](https://arxiv.org/abs/2609.38872)
- Literal pools matched against string addresses found 0x4FE0 with 317 matches in 2.3 s at a step of 0x10; a step of 0x40 or more gave a wrong answer. One firmware only — [lumagi blog](https://lumagi.github.io/posts/finding-arm-firmware-base-with-literal-pools)
- Binary Ninja's BASE: analyse at 0, collect pointers, drop outlier clusters, count matches per candidate, show the top 10. No accuracy rate published — [Binary Ninja 2024](https://binary.ninja/2024/05/21/automatically-identifying-base-addresses.html) (vendor)

**Processor**
- Matching the firmware's MMIO accesses against SVD-derived memory maps from two sources (1,323 and 736 distinguishable groups): exact MCU for 15 of 34 images (44 %), in the top three for 20 of 34 (59 %); series right for 24 of 42 (57 %) — [Malaschonok, SDIoTSec 2026](https://sdiotsec.github.io/accepted_papers/sdiotsec26-final7.pdf)
- Limits: many MCUs have identical maps (largest group 163 devices); RAM is often missing from SVDs, which misled one ranking; coverage is almost only Cortex; 81 % of targets had at least their series in the data — [same](https://sdiotsec.github.io/accepted_papers/sdiotsec26-final7.pdf)

**Function starts**
- On raw Thumb-2 binaries, disassemblers miss or invent many function starts. IDA 6.8 beat a newer version on the tested images — [Polypyus, BAR 2021](https://www.ndss-symposium.org/wp-content/uploads/bar2021_23004_paper.pdf) (older)

**RTOS and libraries**
- An LLM-with-retrieval method reports 90.59 % accuracy for standard library function names on Zephyr firmware across nine architectures; the file is a proof copy (search summary) — [Lancaster eprint](https://eprints.lancs.ac.uk/236141/1/IoT-59503-2025_Proof_hi.pdf)
- I found no published accuracy for FLIRT, FunctionID or BSim signatures of FreeRTOS or Zephyr across compiler versions. A tutorial suggests building one signature database per library — [zignatures tutorial](https://datanoisetv.github.io/practical-reverse-engineering/part2/10-symbols-zignatures) (search summary)

### Inferences
- **Vote with several kinds of evidence, count each target once.** Distinct vector entries that land on function prologues, string pointers from literal pools, absolute function pointers, and known flash bases per vendor. Search for vector tables at every aligned offset, not only at 0. This directly answers the three failure causes.
- **Bootloader/app split falls out of the same scan.** Every plausible vector table is a candidate image start. A write to VTOR (0xE000ED08) followed by loading SP and branching marks the jump. Padding runs of 0xFF and per-block entropy give the borders.
- **The board scan is the best chip identifier.** A legible MCU marking (`F051K6` is already decoded by the SMD decoder) reduces the 44 % problem to a lookup. Use the access map as a check, not the main source.
- **Protocols.** With SVD names, functions writing UART/SPI/I2C/CAN data registers become drivers; their callers and string tables show the protocol layer. I2C addresses and SPI opcodes seen as constants can be matched to parts on the board. This is reasoning, not a measured method.
- RTOS from strings first (`FreeRTOS`, `tskIDLE`, `IDLE`, Zephyr's boot banner), then SVC/PendSV/SysTick handler shape, then function signatures.

### Gaps
- No measured success rate found for bootloader/app splitting or for automatic protocol recovery on bare-metal images.
- All evaluations are for Cortex-M. For dsPIC, C2000, AVR and DSP56300, which embeddyn also covers, no comparable data was found.

## D. How is firmware compared between versions, and how are SBOM and vulnerability matching done for monolithic firmware?

### Takeaway
Function-level diffing is mature and can run locally (ghidriff), provided base and function starts are right. SBOM for a stripped RTOS image has no proven method: treat automatic results as candidates with evidence, and prefer the SBOM from the build when source exists.

### Cited Findings
- ghidriff: one command; reports added, deleted and modified functions plus string and call changes; Markdown, JSON and side-by-side output; `--base-address` for raw firmware; version tracking plus BSim by default; targets Ghidra 12.2, CI also on 12.0.4 and 12.1.4 — [ghidriff README](https://raw.githubusercontent.com/clearbluejar/ghidriff/main/README.md)
- It warns that one experimental option can pair small look-alike functions wrongly on stripped updates — [same](https://raw.githubusercontent.com/clearbluejar/ghidriff/main/README.md)
- BinDiff and Diaphora perform poorly on raw ARM binaries because they need correctly found functions. Polypyus matches byte patterns learned from known binaries, without a disassembler, and feeds the found functions back to them — [BAR 2021](https://www.ndss-symposium.org/wp-content/uploads/bar2021_23004_paper.pdf) (older)
- cve-bin-tool recognises over 350 common components in binaries and can check an existing SBOM — [repo](https://github.com/ossf/cve-bin-tool)
- A 2026 SBOM triage paper names stripped, statically linked code as the difficulty and excludes non-Linux RTOS (search summary) — [arXiv 2601.01308](https://arxiv.org/abs/2601.01308v1)
- Another paper on SBOMs from binaries says 100 % coverage should not be expected (search summary) — [arXiv 2502.12837](https://arxiv.org/pdf/2502.12837)
- EU Cyber Resilience Act: reporting duties since 11 September 2026, full obligations from 11 December 2027 (search summary; one syndicated article gives a conflicting reporting date) — [Irish NCSC](https://ncsc.gov.ie/cra/), [Goodwin](https://www.goodwinlaw.com/en/insights/publications/2026/09/alerts-lifesciences-technology-preparing-for-eu-cyber-resilience-act)

### Inferences
- Diff in three layers, cheapest first: (1) address-aware image diff (rebuild both images from HEX/UF2/ELF, so relocated records do not appear as changes); (2) strings, vectors and section changes; (3) function diff through Ghidra. Layers 1 and 2 need no new dependency; `compare()` is the start of layer 1.
- Useful engineering case beyond security: prove that a rebuilt legacy firmware equals the shipped one, or show exactly what differs.
- For the SBOM, record per component: name, version or range, evidence (string at offset, signature score), confidence, and who confirmed it. Only then query CVEs. A version string proves presence of the string, not that the vulnerable function is linked.

### Gaps
- No peer-reviewed SBOM or CVE matching evaluation for bare-metal/RTOS images was found.
- ghidriff was not run here; its quality on Cortex-M images is unmeasured.

## E. How do rehosting projects use this, and what does it mean for Renode?

### Takeaway
Fully automatic rehosting of unknown images still mostly fails: 34.5 % of real Cortex-M images could be fuzzed by at least one tool, with about 10 % mean coverage. Memory layout and peripheral behaviour are the bottleneck. embeddyn's human-guided Renode path with real peripheral models is the right approach; it lacks a "what is missing next" loop.

### Cited Findings
- 24 tools studied. Only 1,580 of 4,571 images (34.5 %) could be fuzzed by at least one tool; mean coverage about 10 %, with many false crashes — [SoK](https://arxiv.org/abs/2609.38872)
- Of the 2,468 images with a usable base, P2IM, DICE and AIM failed on all; Fuzzware, MultiFuzz and GDMA each failed on roughly 1,000 — [SoK](https://arxiv.org/abs/2609.38872)
- Inaccurate memory layout caused an estimated 70 % of Fuzzware's and 56 % of MultiFuzz's false crashes — [SoK, table VIII](https://arxiv.org/abs/2609.38872)
- Other causes: missing FPU instructions, long delay loops, interrupts fired without the peripheral's enable bit — [SoK](https://arxiv.org/abs/2609.38872)
- FlexEmu builds peripheral emulators from reusable primitives plus details extracted automatically: 12 peripheral kinds, 15 MCU platforms, 65 of 66 unit tests passed, 42 of 44 firmware rehosted without manual work — [FlexEmu](https://arxiv.org/pdf/2509.07615) (authors' own evaluation)
- Bluezz models peripherals as event-condition-action rules covering MMIO, interrupts and DMA together: over 2.6 times the coverage of earlier tools on 18 BLE targets — [Wang et al. 2026](https://arxiv.org/abs/2608.29737) (abstract)
- Fuzzware works out how each hardware value is used so that only meaningful inputs are varied (77 images); Hoedur and MultiFuzz split the input per peripheral (search summary) — [Fuzzware](https://sites.cs.ucsb.edu/~chris/research/doc/usenix22_fuzzware.pdf), [Hoedur](https://www.usenix.org/system/files/usenixsecurity23-scharnowski.pdf), [MultiFuzz](https://www.usenix.org/conference/usenixsecurity24/presentation/chesser)
- HALucinator replaces vendor HAL functions, so it needs those functions identified first. The main repo is still active (push August 2026) — [repo](https://github.com/halucinator/halucinator)
- Renode: Python peripherals are the documented way to stand in for hardware that firmware needs but the platform lacks; hooks observe accesses — [Renode docs](https://renode.readthedocs.io/en/latest/basic/using-python.html)
- Renode adds register names to `LogPeripheralAccess` output for conforming models (search summary) — [Renode peripheral guide](https://renode.readthedocs.io/en/latest/advanced/writing-peripherals.html); Renode's own platform files call `ApplySVD` and `Tag` (search summary) — [stm32l552.repl](https://opensecura.googlesource.com/3p/renode/renode/+/97de61b34ccd38d689e7945e6bc1329841dd4374/platforms/cpus/stm32l552.repl)

### Inferences
- **The missing piece is a coverage loop:** run, collect accesses to unmodelled addresses, name them with the SVD, rank by "blocks progress" (polled in a tight loop) and count, offer a stub (constant, echo, ready-bit toggle), rerun. `pc_hotspots`, `sfr_coverage` and `peripheral_skeleton` in the MCP kit are three quarters of it.
- Write stubs down as assumptions. A stubbed ready bit makes firmware run; it does not prove hardware behaviour.
- Compare with the real device where one is available: an MMIO or UART trace from both, using the existing `compare_traces`.
- Fuzzing is a later, optional step for security review, not a first feature.

### Gaps
- No published success rate for LLM-generated Renode peripheral models was found.
- The exact log text Renode prints for unmodelled accesses, and its speed cost, were not checked by running it.

## F. What is the state of the art in PCB reverse engineering?

### Takeaway
X-ray CT plus 3D segmentation works in the laboratory, on very few boards. From photos, no open tool delivers a trustworthy netlist. Schematic images are better researched, but published connectivity (84 % for a dedicated pipeline, about 52 % for the best general vision model) still needs review. For a workbench, assisted correction and continuity measurement beat more automation.

### Cited Findings
- X-ray CT with a 3D U-Net trained on synthetic data: IoU 0.975 and F1 0.987 on the test set; the extracted pseudo-netlist was compared with the known design of one self-made two-layer board, plus a partly imaged commercial board. One scan can take several hours — [Phoulady et al., Sci. Rep. 2025](https://doi.org/10.1038/s41598-024-84635-2) (full text read via [PMC11742021](https://pmc.ncbi.nlm.nih.gov/articles/PMC11742021/))
- PCBnet, schematic images: over 300 designs; 94.54 % component mAP, 98.57 % text accuracy, but 84.47 % end-to-end connectivity — [arXiv 2608.27923](https://arxiv.org/pdf/2608.27923)
- SCHetch, 13 vision-language models rebuilding schematics from images: best mean netlist Jaccard 51.9 % (search summary, December 2026) — [listing](https://deeplearn.org/arxiv/893507/schetch:-benchmarking-vlms-for-verifiable-pcb-schematic-reconstruction-from-images)
- OmniSch, 1,854 schematics: current models struggle with precise grounding and consistent topology on dense drawings (search summary) — [arXiv 2604.00270](https://arxiv.org/html/2604.00270)
- FICS-PCB: 8,685 images of 31 boards, 75,965 annotated components, for component inspection rather than nets (search summary) — [ePrint 2020/366](https://eprint.iacr.org/2020/366) (older)
- pcbre, an open PCB reverse engineering toolkit: last push March 2024, no licence detected — [repo](https://github.com/pcbre/pcbre)
- OpenBoardView is active (push September 2026) and shows `.brd` board views — [repo](https://github.com/OpenBoardView/OpenBoardView)
- KiCad users report that drawing the schematic first and pushing its netlist to the board is easier than creating nets in the board editor (search summary, forum) — [KiCad forum](https://forum.kicad.info/t/impressions-of-reverse-engineering-in-kicad/71412)
- A board house advises confirming with a meter, since electrical data overrides optical scans (search summary, vendor) — [JLCPCB](https://jlcpcb.com/blog/pcb-reverse-engineering-guide)
- Flying-probe machines can produce board data without destroying the board (search summary) — [overview](https://wikipedia.com/wiki/PCB_reverse_engineering)

### Inferences
- embeddyn's own published vector-PDF result (87/82 %) is in the same range as PCBnet's 84 %, though metric and data differ, so they are not directly comparable. The weak spots are dense raster pages and markings.
- **Guided continuity checking is the best value.** Do not ask for all pin pairs. Rank the doubtful links (guessed pins, copper under parts, vias under solder, nets with one pin, power nets) and propose the few measurements that settle most of them. Use chip knowledge: a decoded MCU has known VDD/GND/SWD pins, so its power pins must join.
- **Firmware as electrical evidence:** pins the firmware configures as UART, SPI or ADC should reach matching parts. Mismatches point to a wrong net or a wrong chip. I found no other tool that does this; embeddyn holds both sides.
- X-ray: accept layer pictures as extra registered layers, rather than building CT segmentation.

### Gaps
- No measured accuracy found for netlists from ordinary photos, for trace/via segmentation on FICS-PCB/FPIC, or for IC-marking OCR on board photos.
- No reliable figures for flying-probe or manual tracing time and cost; no open flying-probe reverse engineering tool found.

## G. What do studies of LLM/MCP-assisted reverse engineering show?

### Takeaway
Help is real for first-pass summaries, known algorithms and less experienced users. Experts gain little, and rare hallucinations cost disproportionate time, especially invented vulnerabilities. Suggestions must stay marked as unconfirmed and be tested by execution.

### Cited Findings
- Study with 48 participants (24 experts, 24 novices), 109 hours, two challenge binaries: novices' understanding rate rose about 98 % (0.04 to 0.07), level with experts; experts showed little change — [Basque et al., NDSS 2026](https://www.ndss-symposium.org/wp-content/uploads/2026-f380-paper.pdf)
- Function naming: LLM 85 % vs humans 66 % on 13 known-algorithm functions; on 37 other functions 57 % vs 65 %, no significant difference — [same](https://www.ndss-symposium.org/wp-content/uploads/2026-f380-paper.pdf)
- For experts, four functions with common algorithms went at least 2.4 times faster; two custom functions went more than three times slower — [same](https://www.ndss-symposium.org/wp-content/uploads/2026-f380-paper.pdf)
- LLM-made names and comments rose by at least 66 % but did not correlate with understanding; names made by the analyst did — [same](https://www.ndss-symposium.org/wp-content/uploads/2026-f380-paper.pdf)
- Three participants reported a buffer overflow that did not exist, suggested by the LLM. Overall misunderstandings were equal with and without LLM (10 write-ups each) — [same](https://www.ndss-symposium.org/wp-content/uploads/2026-f380-paper.pdf)
- Limits of the study: static tools only, two challenges, not bare-metal firmware — [paper page](https://adamdoupe.com/publications/decompiling-synergy-ndss2026.md) (search summary)
- Execution feedback helps in the neighbouring task of writing firmware: 598 tasks, eight models; 99.7 % of builds compiled, yet 19.9 % of the compiled firmware failed at run time. Interactive emulated hardware raised pass rates by 4.9 to 14.7 points — [EmbedGym 2026](https://arxiv.org/pdf/2611.21845) (authors' own benchmark)
- FirmCure (LLM rehosting of Linux firmware): two images did not reach full service in 45 minutes, the agent repeating unproductive attempts (search summary) — [arXiv 2606.24549](https://arxiv.org/pdf/2606.24549)
- pyghidra-mcp gives agents headless Ghidra under Apache-2.0 — [repo](https://github.com/clearbluejar/pyghidra-mcp)

### Inferences
- Good uses here: explain one function, name known algorithms, draft a register-level driver description, draft a peripheral stub. Poor use: "find the vulnerabilities".
- Every suggestion needs a state (suggested / confirmed by a person / confirmed by execution), its evidence address, and the model name. Never write a suggestion silently into the project.
- Strings and symbols in a firmware image are untrusted input to a model (prompt injection). Default to local models or an explicit opt-in, since images may be confidential.

### Gaps
- No controlled study of LLM or MCP help on bare-metal firmware was found, and no evaluation of prompt injection through firmware content.

## H. Which concrete improvements follow?

### Takeaway
Do items 1-5 first: small to medium work, almost no new dependencies, and every later item depends on them. The distinctive feature is item 11: checking firmware and board against each other.

### Cited Findings
Evidence for each row is in the section named in the column; repository paths are in section A.

| # | Improvement | Task it speeds up | Today | Missing | Effort | Dependencies / licence | Evidence |
|---|---|---|---|---|---|---|---|
| 1 | **Fix architecture names and skip undecodable data**; start raw disassembly at the reset vector | Opening any RISC-V, x86 or PPC ELF, or raw image | Defects shown in A | Mapping, skip-data, start address | S | none | A |
| 2 | **One memory image for all formats** (ELF, HEX, UF2, S-record, COFF, raw) with addresses | Reading, comparing, emulating dumps | Ranges only for HEX/UF2 | Image model, export to BIN/ELF through `flashdump.py` | S-M | none | A |
| 3 | **Block map**: entropy, padding, code, strings and vector tables along the image; click to jump | Finding bootloader, app, data, encrypted parts | One entropy value | Per-block analysis and map view | S-M | none | B, C |
| 4 | **Base address and vector candidates**, ranked, with evidence and an "apply" button | First hours on a raw dump | Base typed by hand | Multi-evidence voting, duplicates counted once, all offsets | M | none; binbloom (Apache-2.0) as cross-check | C |
| 5 | **SVD layer**: register and field names on every constant MMIO access; "peripherals used" table | Understanding drivers | SVD only for debugging | Literal-pool address tracking, SVD choice by part | M | SVD files (vendor terms vary; collection Apache-2.0) | B, C |
| 6 | **Chip suggestion** from scan marking, ID strings, memory map and access map; top three shown | Choosing the platform | User chooses | Matcher and evidence view | M | item 5 | C |
| 7 | **Ghidra as optional engine**: headless job; functions, call graph, cross-references, decompiled C; names stored in the project and exported back | All deeper analysis | Linear listing, 2,000 instructions | Tool detection, job runner, cache by SHA-256 + base + Ghidra version, views | M-L | Ghidra 12.x (Apache-2.0), JDK 21 (12.1) or 25 (12.2) | B |
| 8 | **Version compare view**: image, strings/vectors, then functions | Field versions, rebuilt legacy code | `compare()` without a UI | UI, address awareness, function layer | S for image, M for functions | ghidriff (GPL-3.0, separate process) or own version-tracking script | D |
| 9 | **Library and RTOS recognition**: strings first, then signatures built from the user's SDKs with known compiler versions | Ignoring 3rd-party code, thread and queue names | none | Signature builder, BSim/FunctionID database | M-L | item 7; H2 BSim local file | C, D |
| 10 | **"What is missing" loop for Renode**: unmodelled accesses named by SVD, ranked, with stub proposals and a written list of assumptions | Getting unknown firmware to boot | Pieces in the MCP kit | Lab view, ranking, one-click stub and rerun | M | items 2, 4, 5 | E |
| 11 | **Firmware/board cross-check**: pins, buses, I2C addresses and chip selects from firmware against scanned nets and Pins | Finding wrong nets, wrong chip, unknown parts | Driver check needs source; Pins compares schematic to plan | Pin-mux extraction per family, mismatch list | M-L | items 5, 6; start with STM32 | F |
| 12 | **Scan correction**: join, cut, rename nets; set pin 1; confirm; undo; each fact keeps its source | Turning a draft into a usable netlist | Only markings can be typed | Edit layer over `board.json`, survives re-scan | M | none | A, F |
| 13 | **Guided continuity list**: fewest measurements for most doubt removed; enter beep / no beep | Manual tracing | none found | Ranking, entry screen, later a meter via serial | S-M | item 12 | F |
| 14 | **Photo capture help and local tiles**: size, blur and glare check before the scan; marking crops shown for quick typing | Low marking yield (2-3 of 18) | Report after the scan | Pre-check, crop gallery ordered by importance | S | none | A |
| 15 | **Component list (SBOM) with evidence**, CycloneDX export, optional CVE lookup | Maintenance, CRA preparation | none | Version-string rules, confirmation state, export | M | cve-bin-tool (GPL-3.0, separate process) or own rules | D |
| 16 | **Container unpacking before analysis** | Update files with headers or archives | Detection only | Optional unblob call in a sandbox | S | unblob (MIT) plus system extractors | B |
| 17 | **Assistant with proof**: explains or names one function; states suggested / confirmed / executed | First pass, less experienced users | MCP kit is about emulation | RE tools in the kit, evidence states | M | item 7; pyghidra-mcp (Apache-2.0) | G |
| 18 | **RE dossier**: one page per product with chip, memory map, pins, nets, components, assumptions, open questions, hashes | Documentation, handover | Separate reports | Generator | S-M | items above | A |

### Inferences
- **Order.** First: 1, 2, 3, 14, image part of 8. Second: 4, 5, 6, 12, 13. Third: 7, 10, 11, 18. Then 9, 15, 16, 17.
- **Not recommended now:** own decompiler, bundled EMBA/FACT, own X-ray CT segmentation, automatic fuzzing, AI-only net extraction. Reasons: high cost, Linux focus, few boards, 34.5 % success, about 52 % netlist agreement.
- **Test set.** Build known firmware (several MCUs, GCC versions, -Os/-O2), strip it, add headers and offsets, and measure base, chip and library hit rates in CI. The schematic scanner's reference score is a good model for this. The published tools lack ground truth, so an own number is worth having.
- **Safety.** Treat images and archives as hostile input: size limits (the Gerber zip reader has them already), a sandbox for external extractors, no upload by default.

### Gaps
- Effort sizes are estimates without a prototype. Ghidra run time on typical images was not measured.
- SVD files carry vendor licences; redistribution must be checked per vendor before shipping any.

## I. What is the best end-to-end workflow from an unknown board to a documented, emulated system?

### Takeaway
Work in a loop between board, firmware and emulation, where each checks the other two, and record every fact with its source and confidence. embeddyn covers most stations already; the links between them are missing.

### Cited Findings
- The existing guide sets the frame: capture the system, collect primary sources, split by time scale, audit the emulator, complete it, verify with scenarios, keep the record — Repo: `docs/guides/emulate-a-product.md`
- It warns to check emulator support by running code rather than trusting platform names — Repo: `docs/guides/emulate-a-product.md`
- Later stages fail mostly because of wrong inputs from earlier ones (base, memory layout) — [SoK](https://arxiv.org/abs/2609.38872)
- Execution as judge: a claim about code counts once a run confirms it — [ripcord](https://github.com/DavidClawson/ripcord) (self-reported)

### Inferences

| Step | Do | Lab today | After the improvements |
|---|---|---|---|
| 0. Permission and record | Note ownership/authorisation, serial, revision; open the dossier | none | 18 |
| 1. Documents first | Look for Gerbers, IPC-356, schematic PDF, BOM; they beat photos | Scan: board files, schematic | same |
| 2. Photograph and scan | Both sides, close-ups; type unread markings, MCU first | Scan: board photos, SMD decoder | 14 |
| 3. Identify the chips | MCU, memories, transceivers, regulators; get datasheet and SVD | SMD decoder | 6 |
| 4. Settle the nets | Measure power, ground, reset, debug, clock, then buses | overlay only | 12, 13 |
| 5. Get the image | Own update file, or read-out by debug probe where permitted; read twice, compare hashes. If the chip is read-protected, stop and ask the owner or maker for the image | OpenOCD Studio, `flashdump.py` | 2 |
| 6. Triage | Unpack, block map, base, vector tables, bootloader/app | Summary tab | 3, 4, 16 |
| 7. Understand | Peripherals used, RTOS and libraries, drivers, then the application | listing, strings | 5, 7, 9, 17 |
| 8. Cross-check | Firmware pins and buses against nets; resolve every mismatch | Pins (schematic vs plan) | 11 |
| 9. Emulate | Nearest platform, load, run; model what is missing, note assumptions | "+ Emulation", MCP kit | 10 |
| 10. Validate | Same stimulus on device and emulation: UART, CAN, pin timing | runs, scopes, trace compare | comparison report |
| 11. Document | Schematic, memory map, protocol, components, open questions | docs by hand | 15, 18 |

- Steps 2-4 and 5-8 can run in parallel; step 8 joins them. That join is where errors in either branch become visible cheaply.
- Exit test for "documented": another engineer can rebuild the emulation from the dossier alone, and each stated fact names its source.

### Gaps
- No study measures time saved by such an end-to-end workflow. The step order is reasoned from the cited failure causes and the existing guide.
- Legal conditions for read-out and analysis differ by country and contract and were not researched.
