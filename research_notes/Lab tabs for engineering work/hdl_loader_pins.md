# HDL, FPGA loader and Pins tabs: improvements for real engineering work

State: 22 December 2026. Repository claims cite paths in the checkout (submodules: openhdl-designer ce0d5b3, openFPGALoader 6de871e, pin_configurator 8d03c5c, fpga_emulator 73dc0a0). Web claims cite URLs. Effort is a judgement from reading the code, not a measured estimate: S = days, M = one to three weeks, L = more than that, for one developer. No tool was run on hardware. Two generator functions of the pin configurator were called in memory to check their output; nothing was written.

Short paths used below: `ohdl/` = `externals/openhdl-designer/`, `ofl/` = `externals/openFPGALoader/`, `pc/` = `externals/pin_configurator/`, `femu/` = `externals/renode/tools/fpga_emulator/FPGA-Emulation-Pilot/`.

Suggested order over all three tabs:

| # | Tab | Item | Effort | Why first |
|---|---|---|---|---|
| 1 | Pins | P1 fix STM32 and nRF Zephyr output | S-M | current output is wrong, not just incomplete |
| 2 | Pins | P2 correct clock limits and STM32 clock nodes | M | accepts 3200 MHz today |
| 3 | HDL | H1 lint + clock/reset crossing check | S lint, M crossings | the crossing analysis already exists in the emulator |
| 4 | HDL | H2 bring your own testbench (cocotb), regressions | M | debugging is the largest verification cost |
| 5 | Loader | F1 image inspector and F2 safe flash job | S-M | prevents wrong-part and unrecoverable writes |
| 6 | HDL | H3 timing report view | S-M | nextpnr already writes the data |
| 7 | HDL | H4 logic analyser and live registers | L | biggest gap on real boards |

## FPGA work (HDL tab): what saves the most time, and what is missing?

### Takeaway
Industry surveys say verification and debugging dominate and bugs still escape. The HDL tab can generate, simulate and build, but it has only a generated stimulus testbench, no lint or crossing check in the UI, no formal, and only an Fmax number for timing. Most of the missing tools are already in the OSS CAD Suite that the tab uses.

### Cited Findings

Evidence on where time goes
- 87 % of FPGA projects reported non-trivial bug escapes into production (2024 study, 597 participants across the study) — [Siemens/Wilson 2024 FPGA report page](https://verificationacademy.com/topics/planning-measurement-and-analysis/wrg-industry-data-and-trends/2024-siemens-eda-and-wilson-research-group-fpga-functional-verification-trend-report/)
- Older (2022): 16 % of FPGA projects had no escapes; logic or functional flaws were the leading type; design errors were the leading root cause, with changing or incomplete specifications a recurring problem; 70 % of projects were behind schedule — [Wilson 2022, part 2](https://blogs.sw.siemens.com/verificationhorizons/2022/10/24/part-2-the-2022-wilson-research-group-functional-verification-study/)
- Older (2022): FPGA design engineers spent 42 % of their time on verification; verification engineers spent more time on debugging than on any other activity (no percentage in the text) — [Wilson 2022, part 4](https://blogs.sw.siemens.com/verificationhorizons/2022/11/06/part-4-the-2022-wilson-research-group-functional-verification-study/)
- Caution: the sponsor sells verification tools.

What good looks like
- cocotb 2.1.0 came out on 1 September 2026, compatible with 2.0; it adds stackable skip/xfail/parametrize decorators and Python 3.14, and drops Python 3.6 to 3.8 — [cocotb 2.1](https://www.cocotb.org/2026/09/01/cocotb-2.1)
- cocotb's Python runner replaces the Makefile flow, works with pytest and has a `waves` option; the docs still call it experimental — [cocotb runner](https://docs.cocotb.org/en/stable/runner.html)
- cocotb needs Verilator 5.036 or newer — [cocotb simulator support](https://docs.cocotb.org/en/v2.0.1/simulator_support.html)
- SBY (SymbiYosys) does bounded and unbounded checks of safety properties, generates test benches from cover statements, checks liveness, and can pick the engine itself (autotune) — [SBY docs](https://yosyshq.readthedocs.io/projects/sby/en/latest/)
- nextpnr's `--report` JSON holds utilisation and Fmax per clock — [nextpnr report.md](https://sources.debian.org/src/nextpnr/0.9-1/docs/report.md); its source also writes a `critical_paths` array with `from`, `to` and path segments, including cross-domain paths, and `--detailed-timing-report` adds per-net timing — [report.cc](https://sources.debian.org/src/nextpnr/0.9-1/common/kernel/report.cc)
- Open linters (slang, Verible, Verilator) are described as limited to syntax and pattern analysis on the syntax tree — [Qihe paper, January 2026](https://arxiv.org/html/2601.11408v1). OpenTitan lints with Verilator and Verible but did CDC with a proprietary tool (older document) — [OpenTitan lint README](https://opensecura.googlesource.com/3p/lowrisc/opentitan/+show/03a87c06cdfb9e8fac5dc931d30d0bb364cf80cf/hw/lint/doc/README.md)
- PeakRDL takes SystemRDL 2.0 and makes SystemVerilog register blocks, C headers, HTML pages and a UVM model, and imports/exports IP-XACT — [PeakRDL README](https://raw.githubusercontent.com/SystemRDL/PeakRDL/main/README.md)
- PeakRDL-regblock is LGPL-3.0; the generated code belongs to the user — [regblock licensing](https://peakrdl-regblock.readthedocs.io/en/stable/licensing.html)
- Project Apicula supports Tang Nano, 1K, 4K, 9K, 20K, Primer 20K and 25K with Yosys, nextpnr-himbaechel and `gowin_pack`; the 138K and 60K are early; MIT licence — [Apicula](https://github.com/YosysHQ/apicula)
- The Surfer wave viewer (EUPL-1.2) reads VCD, FST and GHW, can be embedded as an iframe from a local copy and is controlled with `postMessage` — [Surfer repository mirror](https://codeberg.org/whitequark/surfer); its message API for embedding without an iframe is called unstable there

What embeddyn has (do not propose again)
- Model, IP-XACT 1685-2014 export and 2009/2014/2022 import, register banks for APB4, AXI4-Lite, Wishbone and Avalon-MM, C header, Markdown page, vendor import/export, constraint readers and writers, wave window, netlist viewer: `ohdl/docs/FEATURE_MATRIX.md`
- Structural checks only (bus modes, port maps, address overlaps, duplicate pins, clock period): `ohdl/packages/model/src/checks.ts`
- Simulation always uses the generated testbench `tb/testbench.sv` with Icarus or Verilator, one run at a time; Verilator warnings are made non-fatal: `ohdl/apps/server/src/flows.ts`
- Its own listed limits: no FST, no CDC/RDC, no formal in the UI, no timing beyond Fmax, byte strobes ignored in the register bank, no VHDL simulation or synthesis: `ohdl/docs/FEATURE_MATRIX.md`
- SBY, EQY, MCY, GHDL, slang, cocotb's Python and Surfer are listed as parts of the suite and detected, but not driven: `ohdl/docs/OSS_CAD_SUITE.md`
- Gowin and MachXO2 stop after synthesis; place and route is driven only for iCE40, ECP5, Artix-7 and Spartan-7: `familyFlow` in `ohdl/apps/server/src/flows.ts`
- Clock analysis already exists outside the UI: `femu/clocking.py` finds the source of every register clock, setup and hold problems, crossings and whether a second register follows, combinational loops and phase relations. Delay graphs exist for Gowin and 7-series: `docs/tools/fpga-emulator.md`

### Inferences

Proposed improvements, HDL tab

| ID | Improvement | Task it speeds up | Today | Missing | Effort | Dependencies, licence |
|---|---|---|---|---|---|---|
| H1a | Lint on save: `verilator --lint-only -Wall`, results in the Messages dock with a link to the unit, and waivers with a reason | first-pass bug finding | integrity checks of the model | HDL lint | S | Verilator (already used) |
| H1b | Clock and reset report: list of clock domains, every crossing, whether it has a synchroniser, constraints that are missing | bugs that simulation does not show; review before release | `femu/clocking.py`, only for decoded images and only per case | show it after Build for 7-series and Gowin images; later, a version on the Yosys netlist for all families | M (images), L (netlist) | own code. Say clearly that it is structural and does not replace a sign-off CDC tool |
| H2 | Own testbenches: SystemVerilog or cocotb files in the project, a test list, seeds, parallel runs, pass/fail table, JUnit file, wave of the failed test opened at the failure | debugging, regression, CI | one generated testbench | test list, cocotb runner, results history | M | cocotb (BSD, check at import); the runner is experimental, so keep it behind an adapter |
| H2b | cocotb register model generated from the memory map, with reset, read/write and access-type tests made automatically | register bank and driver bring-up | C header, Markdown page | Python register model, automatic tests | S-M after H2 | own code |
| H3 | Timing view: worst paths per clock with logic and routing share, source names, cross-domain paths, comparison with the last build | timing closure | Fmax per clock (`pnr.json` is read, `critical_paths` ignored) | reading and showing the paths | S-M | the openXC7 nextpnr-xilinx fork has to be checked for the same JSON fields |
| H3b | Build history: device use, Fmax, warnings, tool versions, image SHA-256 and git revision per build; seed sweep for place and route | reproducible releases | last result only | stored build records | S-M | none |
| H4 | See the next section (logic analyser, live registers) | board debugging | pin-only probe | internal signals, trigger, capture | L | |
| H5 | Formal check of a unit: assertions and cover points in the component editor; ready-made properties for the generated register banks and bus interfaces; counterexample opened in the wave window | protocol and FSM corner cases; design errors are the leading root cause | no formal in the UI | SBY job, property templates | M | SBY in the suite; solver licences to be checked |
| H5b | Equivalence check after refactoring or vendor import | reverse engineering, porting | none | EQY job on two versions | M | EQY in the suite |
| H6 | SystemRDL import and export; byte strobes in the register bank | sharing one register source with firmware | IP-XACT, C header | SystemRDL; strobes | S (strobes), M (SystemRDL) | call PeakRDL as a separate process (LGPL-3.0) or go through its IP-XACT exchange |
| H7 | Gowin build: `nextpnr-himbaechel` and `gowin_pack` | cheap prototyping boards; the emulator already runs Tang Nano 20K images | synthesis only | a `pnr` entry like ECP5's, and a pin list | S-M | Apicula MIT, in the suite |
| H8 | FST files and large traces: Surfer as an optional viewer | long simulations | VCD only, cut at 48 MB (`flows.ts`) | FST | S-M | EUPL-1.2: ship as a separate program or iframe, review the licence |
| H9 | VHDL through GHDL for simulation and synthesis | most imported industrial projects | generation only | GHDL jobs | M | GHDL is GPL: run as a separate process |

- H1a, H3 and H7 are the cheapest: the tools and output files are already there.
- For reverse engineering, H5b plus the image reader (F4 below) is the distinctive combination: a decoded netlist can be compared with a rebuilt source.

### Gaps
- The 2024 percentages for debugging time, root causes, clocking flaws, formal and Python adoption are only in figures or the full PDF, which was not read.
- No independent measurement was found of time saved by cocotb, formal or lint. The ranking is reasoned from the surveys and the code.
- No mature open-source CDC tool was found in one search; that is not proof that none exists.
- cocotb, SBY and solver licences were not checked at the source.

## On-chip debugging: ILA, LiteScope, virtual JTAG, live registers

### Takeaway
The tab's probe reads and forces only the top unit's pins over a UART. Engineers expect triggered capture of internal signals and register access over the JTAG cable that is already connected. That is the largest functional gap on real boards.

### Cited Findings
- LiteScope offers signal peek/poke, a logic analyser with configurable triggers, subsampling, block RAM storage and optional run-length coding; bridges over UART, Ethernet and PCIe; export to VCD, sigrok and CSV; two-clause BSD licence. It has no standalone Verilog generator and is instantiated in a LiteX/Migen design — [LiteScope](https://github.com/enjoy-digital/litescope)
- BSCANE2 connects the running design with the dedicated JTAG pins; each instance serves one of USER1 to USER4 — [AMD UG953](https://docs.amd.com/r/2023.1-English/ug953-vivado-7series-libraries/BSCANE2)
- On Xilinx and most Lattice FPGAs a user scan chain is made by instantiating BSCANE or JTAGG; Intel has its own primitive — [Tom Verbeure, 2021](https://tomverbeure.github.io/2021/10/30/Intel-JTAG-Primitive.html)
- Microwatt uses the ECP5 JTAGG port for its debug interface, tested on an OrangeCrab — [Microwatt commit](https://git.openpower.foundation/cores/microwatt/commit/9c64f8a98ba63a3ab249f272716ada201fd52aa6)
- embeddyn today: serial bridge at 115200 baud, commands for identify, snapshot and force; needs two pins; no internal signals, trigger or capture; `stty`, so not on Windows; never tried on a board: `ohdl/packages/hdl/src/probe.ts`, `docs/tools/openhdl-designer.md` (Limits)
- The loader exposes an XVC server switch: `--xvc` in `ofl/gui/shared/command.ts`

### Inferences

| ID | Improvement | Task it speeds up | Missing today | Effort | Dependencies |
|---|---|---|---|---|---|
| H4a | Live registers: a bus master in the probe, and a register page made from the memory map with read, write, field view, watch list and saved snapshots | bring-up, driver work, production test | register access on the board or the emulator | M | same serial protocol, two new commands; works in the emulator first |
| H4b | Logic analyser: choose signals in the design or netlist, depth, trigger (edge, value, sequence), capture in block RAM, show in the existing wave window beside the simulation | board debugging | everything | L | own small core is easier to fit than LiteScope, because LiteScope needs LiteX. Its feature list is a good specification |
| H4c | JTAG transport for the probe (BSCANE2, JTAGG) | boards with no free pins | UART only | L | family primitives; openFPGALoader has no command for user registers in its CLI, so a small addition or OpenOCD is needed |
| H4d | Serial port on Windows, and a hardware check on one iCE40/ECP5 board and one Artix-7 board | trust in the feature | documented as untested | S-M | boards |

- Do H4d and H4a before H4b. The probe has never run on a board, so a capture core built on it would rest on an unproven link.
- The same capture view for emulator and board lets a user compare both traces of one design, which vendor tools do not offer in one window (inference, not checked for every vendor).

### Gaps
- LiteX's JTAG bridge protocol was not documented in the pages found; read `litex/soc/cores/jtag.py` before designing H4c.
- No data was found on capture-core resource cost for small iCE40 parts.

## FPGA loading in practice (FPGA loader tab)

### Takeaway
The Control Center covers nearly all options of openFPGALoader. It lacks knowledge of the image and of the job: is this file for this chip, what is in flash now, can the board recover, and what was programmed into which unit.

### Cited Findings

Practice
- On UltraScale, fallback loads a known good design after an IDCODE error, CRC error, watchdog timeout or BPI address wraparound. WBSTAR and BOOTSTS are not cleared by the fallback reset — [UG570 Fallback MultiBoot](https://docs.amd.com/r/en-US/ug570-ultrascale-configuration/Fallback-MultiBoot)
- The golden image should have WBSTAR set to the MultiBoot address, an IPROG command and the watchdog enabled; the update image needs the watchdog too — [UG570 Initial MultiBoot Design Considerations](https://docs.amd.com/r/en-US/ug570-ultrascale-configuration/Initial-MultiBoot-Design-Considerations). For 7-series use UG470 and [XAPP1247](https://docs.amd.com/v/u/en-US/xapp1247-multiboot-spi); their text was not read
- 7-series bitstream encryption was fully broken in 2020 with access to a configuration interface only (Virtex-6 partly; UltraScale not affected by that attack) — [USENIX Security 2020](https://usenix.org/conference/usenixsecurity20/presentation/ender)
- A later unpatchable issue, JustSTART (CVE-2023-20570), affects UltraScale(+) — [arXiv 2402.09845](https://arxiv.org/pdf/2402.09845.pdf)
- AMD bulletin SB-8034 (2 September 2026): optical probing of the ICAP can expose partial-bitstream data on 7-series; the only mitigation listed is physical security — [AMD-SB-8034](https://amd.com/en/resources/product-security/bulletin/amd-sb-8034.html)
- `bit2fasm` of Project X-Ray turns a 7-series `.bit` into readable FASM text — [BYU tutorial](https://byu-cpe.github.io/ComputingBootCamp/tutorials/bit2fasm); X-Ray code is under the ISC licence — [prjxray README](https://raw.githubusercontent.com/f4pga/prjxray/master/README.md)
- `ecpunpack` of Project Trellis turns an ECP5 bitstream into text configuration — [man page](https://manpages.ubuntu.com/manpages/noble/man1/ecpunpack.1.html); Project Trellis documents the ECP5 format — [Project Trellis](https://github.com/YosysHQ/prjtrellis)
- Apicula has `gowin_unpack` for inspecting Gowin images — [Apicula](https://github.com/YosysHQ/apicula)

What embeddyn has (do not propose again)
- Probe scan, chain detection, SRAM and flash writes, dump, offset, protect/unprotect, bulk erase, verify, multi-flash, DNA, XADC and register reads, XVC, confirmation before non-volatile writes, recent files, job history, command log: `ofl/gui/README.md`, `ofl/gui/shared/types.ts`
- Dump, verified write and offset writes are documented as separate commands, including "back up, then write": `ofl/docs/guide/usage.md`
- The register decoder knows STAT, WBSTAR and BOOTSTS on Xilinx parts: `ofl/src/vendors/xilinx.cpp` (about lines 1647 to 1726). The GUI passes the register name through and shows text output only
- The job list lives in memory and is lost when the backend stops: `const jobs = new Map` in `ofl/gui/server/index.ts`
- File details in the loader are size and date: `docs/tools/openfpgaloader.md`. The Pins tab's FPGA Bring-up shows SHA-256, a format guessed from the file ending and 256 header bytes as text; it does not read part, design name or date: `inspect_bitstream` in `pc/src/fpga_bringup.py`
- Image readers for iCE40, ECP5, 7-series, Zynq PL, Spartan-6, Virtex-II/4 and Gowin: `docs/tools/fpga-emulator.md`
- Emulated JTAG chips and flash for trying a job without hardware; multiboot and fallback images are among what the emulator does not cover: `docs/tools/openfpgaloader.md`, `externals/renode/tools/fpga_emulator/docs/use/programming.md` line 55

### Inferences

| ID | Improvement | Task it speeds up | Today | Missing | Effort | Dependencies |
|---|---|---|---|---|---|---|
| F1 | Image inspector in the Program page: part and package, design name, build date, tool, compression, CRC, encrypted yes/no, WBSTAR/IPROG/watchdog settings, SHA-256. Stops or warns when the image is not for the detected chip | wrong-file mistakes, identifying unknown images | size and date; IDCODE known from detection | header and packet reader per vendor | S (Xilinx `.bit`), M (Lattice, Gowin, Intel) | reuse the readers in `femu/`; own code |
| F2 | Safe flash job as one button: detect, back up the region, compare, erase and write only when different, verify, reset, read status, report. Restore from backup | field updates, production | each step by hand | a job sequence with stop on error | M | openFPGALoader options exist |
| F3 | Flash map and multiboot planner: golden and update slots on the flash's sector grid, overlap and size checks, required bitstream options for the family, then a test plan that damages the update slot in the emulator first | remote updates that cannot brick the board | raw offset field | layout model, per-family rules, status decode after boot | M-L | UG470/UG570 rules; the emulated flash needs multiboot support for the test |
| F4 | Compare two images or a dump with a file: same or different, then differences by frame/tile, then by feature (LUT, routing, block RAM contents) for the documented families | reverse engineering of own or authorised units, checking a release rebuild, finding what a patch changed | readers used only to build a model | diff view and export; block RAM content viewer | M | Project X-Ray (ISC), Trellis, Apicula (MIT) |
| F5 | Start-up doctor: reads STAT and BOOTSTS and explains in words why DONE is low or a fallback happened | board bring-up | raw register text | parser, explanations, next step | S | Xilinx first; other vendors where the tool reads a status |
| F6 | Production station: locked recipe (image hash, probe, options), operator view with one button, serial number entry, DNA/unique ID, pass/fail, log as CSV/JSON, several probes in parallel | small-series production, traceability | history in memory, no unit record | recipe file, persistent records, operator mode | M | none; parallel runs need the USB serial to be fixed per station |
| F7 | Protection status page: current block protection, which parts of flash are locked, a plain statement of what encryption does and does not protect on the selected family | product security review | protect/unprotect switches | read-out and guidance | S-M | cite the published attacks above; no key handling in the first version |

- F1, F2 and F5 give the most value for the least work. F1's part check needs only data the GUI already has.
- One image inspector should be shared: the loader, FPGA Bring-up and the HDL tab now each show different facts about the same file.
- F4 should say in the UI that it is for own designs, authorised analysis and verification, and should refuse encrypted images instead of trying to decode them. It must not offer decryption.
- An encrypted 7-series image should not be presented as confidential against an attacker with configuration access.
- eFUSE programming should stay out: it is irreversible and openFPGALoader's option list has none (`ofl/src/main.cpp`).

### Gaps
- UG470 and XAPP1247 (7-series) were not read; whether 7-series fallback works in SPI x4 has only a blog source, so check it before F3.
- No survey was found on how often wrong images or failed updates cost time in practice.
- Header formats of Intel and Efinix files were not researched.
- SRAM readback support per vendor is only described as "where supported" in `ofl/docs/guide/usage.md`.

## Pin and clock configuration (Pins tab)

### Takeaway
Two generators must be corrected before adding features: STM32 boards get MSPM0 pin macros in the Zephyr overlay, and the STM32 clock page has no limits and writes nodes and properties that the Zephyr bindings do not use. After that, the features engineers use in vendor tools are the clock solver, automatic pin choice, alternatives and swapping, live code difference and CSV exchange with the schematic.

### Cited Findings

Defects found while checking what exists
- Zephyr overlay for STM32: calling the generator for `stm32l476_lqfp64` with USART2 on PA2/PA3 gives `#include <zephyr/dt-bindings/pinctrl/mspm0-pinctrl.h>` and `pinmux = <MSP_PINMUX(1,MSPM0_PIN_FUNCTION_7)>` for both pins, plus `input-enable`. Cause: `_zephyr_header` and `_zephyr_pinmux_expr` in `pc/src/dts_generator.py` know only RP2040 and MSPM0, and the board file leaves `zephyr_pinmux` and `pinctrl_header` empty. nRF52840 takes the same path in the code (its output was not run)
- Zephyr's STM32 binding expects `STM32_PINMUX('A', 9, AF2)` from `stm32-pinctrl.h`, and lists `slew-rate`, bias, drive and output-level properties — [Zephyr st,stm32-pinctrl](https://docs.zephyrproject.org/latest/build/dts/api/bindings/pinctrl/st%2Cstm32-pinctrl.html)
- The compile test that exists covers an MSPM0 board only: `pc/tests/test_zephyr_codegen.py`
- Clock page: one "STM32 generic" tree stands for F4, L4, G4 and H7 with `max_freq` 170 MHz. Setting N = 400, M = 1, P = 2 from 16 MHz HSI returns 3200 MHz for SYSCLK and all buses without a message, and writes `&clocks { pll-n = <400>; };`: `pc/src/clock_registry.py` (`_compute_stm32`, `generate_clock_config`)
- Zephyr's L4 binding uses `div-m`, `mul-n`, `div-p/q/r`, with N 8 to 86 on L4, M 1 to 8, PLL input 4 to 16 MHz and output at most 80 MHz — [Zephyr st,stm32l4-pll-clock](https://docs.zephyrproject.org/latest/build/dts/api/bindings/clock/st%2Cstm32l4-pll-clock.html). SYSCLK source and bus prescalers belong to the RCC node, with `clocks`, `ahb-prescaler` and `clock-frequency` — [Zephyr st,stm32-rcc](https://docs.zephyrproject.org/latest/build/dts/api/bindings/clock/st%2Cstm32-rcc.html)

What vendor tools offer
- STM32CubeMX2 (first release 16 March 2026, STM32C5 first, CubeMX continues for the others): better pin search, highlighted alternative pins, table view, "Highlight Path" between clocks and peripherals, clock table, live code preview and a difference view of the generated code. Known limits listed by ST include slow large projects and no tracking of hand edits — [ST announcement](https://community.st.com/t5/developer-news/introducing-stm32cubemx2-a-new-flavor-of-stm32cubemx-tool/ba-p/885793)
- STM32CubeMX's manual covers power consumption calculation for a user-defined sequence — [UM1718](https://www.st.com/resource/en/user_manual/um1718-stm32cubemx.pdf) (seen in a listing, chapter not read)
- TI SysConfig finds a pin assignment that meets the entered peripheral needs — [TI SPRUIB7](https://ti.com/lit/pdf/spruib7); its CCS views include Clock Tree and Reserve Peripherals — [CCS guide](https://software-dl.ti.com/ccs/esd/documents/users_guide_ccs_20.5.1/ccs_project-management2.html); for MSPM0 it migrates a project to another device and marks what does not fit — [TI SLAAED1](https://www.ti.com/document-viewer/lit/html/SLAAED1G/GUID-33B52D9D-2185-4FAA-B577-1087C9F65889)
- NXP Config Tools: pin labels, functional groups with de-initialisation, expansion headers, CSV/HTML reports, configuration checks and an "advanced resolver" for clock output errors — [NXP features](https://docs.mcuxpresso.nxp.com/config/latest/features.html)
- Schematic hand-over is weak everywhere: users convert CubeMX CSV to Altium by script — [ST community](https://community.st.com/stm32cubemx-mcus-29/import-pinout-generated-from-stm32cubemx-into-altium-designer-schematic-61190); a thread reports that CubeMX 6.16 lost its KiCad export entry — [ST community](https://community.st.com/stm32cubemx-mcus-29/stm32cubemx-cad-export-options-e-g-kicad-missing-159842)

What embeddyn has (do not propose again)
- Pin assignment, conflicts for duplicate signals, both pulls set, disabled peripheral, external device missing bus or signals: `collectConfigurationHealth` in `pc/web/main.js` (from line 6069)
- Pin summary as CSV: `pinSummaryCsv` in `pc/web/main.js`; KiCad footprint (not symbol or netlist) from a data sheet: `pc/src/package_artifacts.py`
- Two-way comparison of the Lab schematic with the pin plan, with choices when several pins fit: `embeddyn/mechatronics/gui/pinlink.py`, `docs/reference/lab.md` (The schematic's pins and the pin plan). This is ahead of the CSV scripts above, but only for the Lab's own schematic
- STM32 F427/F429 board data generated from the CubeMX database: `pc/tests/test_stm32_board_data.py`
- SysConfig export for MSPM0: `pc/src/ti_sysconfig.py`

### Inferences

| ID | Improvement | Task it speeds up | Missing today | Effort | Dependencies |
|---|---|---|---|---|---|
| P1 | Correct Zephyr pin output per family: STM32 macro or the names in the vendor's pinctrl files, nRF `psels`; refuse to write an overlay for a family without a writer; one `west build` test per family | every Zephyr project outside MSPM0 and RP2040 | family writers, tests | S-M | `hal_stm32` pin files; Zephyr Apache-2.0 |
| P2 | Real clock trees per family with ranges and units, errors in the page, correct `&pll`/`&rcc` output; then a solver: "SYSCLK 80 MHz, USB 48 MHz, CAN 40 MHz from an 8 MHz crystal" gives ranked settings with the error in ppm | first bring-up, UART/CAN/USB clock errors | limits, solver, frequency locks, per-family data | M per first families, L for many | ranges from Zephyr bindings and reference manuals. Until done, mark the generic STM32 tree as a sketch |
| P3 | Pin solver and swap: enter the peripherals needed, keep locked pins, get a valid assignment; for a chosen pin show alternatives; list swaps that keep the function, for layout | schematic capture, PCB escape routing | only manual choice (the Lab comparison lists alternatives for a signal) | M | board data already has the function table; small constraint search |
| P4 | Electrical checks: 5 V tolerance, boot/strap and SWD pins used, oscillator pins, input-only pins, analogue pins on the wrong supply, drive and slew, current per pin and per port group | board review before ordering | none of these found in the checks | M; data work is the larger part | data sheet tables; the existing PDF importer can propose values for confirmation |
| P5 | Errata next to the pin and peripheral: which known problems touch this configuration and silicon revision | avoiding known traps, reverse engineering odd code | nothing found | M for a few parts, L in general | short own summaries with document number and section; do not copy vendor text |
| P6 | Before writing: difference between the generated files and those in the project, with protected user sections | trust on repeated generation | generation and merge exist (`pc/src/config_merge.py`); no difference view confirmed | S-M | none |
| P7 | ECAD exchange: KiCad symbol with the chosen net names, KiCad netlist read-back, CSV import; report of pins that differ from the plan | schematic to firmware consistency on real boards | footprint and CSV export only | M | KiCad files are plain text; RouteCore already imports KiCad netlists (`docs/tools/routecore.md`) |
| P8 | Variants: one project with board revisions A/B/C or a smaller package; matrix of differences; move to another part with a list of what does not fit | product families, second sources in shortages | one board per plan | M | builds on P1, matches Zephyr revisions (next section) |
| P9 | Power estimate per mode with a battery life figure and the source of each number | battery products | none found in the Pins code | L | per-part current tables; label as an estimate. The rest of the Lab may hold parts of this, not checked |

- P1 and P2 come before everything else. Wrong generated code costs more time than it saves.
- P3 plus the existing schematic link is the strongest feature for prototyping, because it closes the loop in one tool.
- For reverse engineering: a reverse mode of P1/P2 would take GPIO and RCC register values from a dump or a Renode run and fill the pin plan and clock tree. Nothing like it was found in the Pins code; effort M per family.

### Gaps
- No usage study was found that ranks pin-tool features; the priority comes from what several vendors ship and from forum requests.
- CubeMX's "resolve clock issues" and power chapters were not read; the page did not load.
- MCUXpresso power groups and schematic routing were not confirmed.
- The VS Code/TypeScript generator (`pc/backend_ts/src/dts_generator.ts`) was not run; expect the same defect, since `clock_registry.ts` line 819 also writes `&clocks`.

## Zephyr 4.x: hardware model v2, devicetree language server, snippets, sysbuild

### Takeaway
The tab writes an overlay and a `prj.conf`. Real Zephyr products need a custom board folder in hardware model v2, checks against bindings before the build, and MCUboot through sysbuild. Editing help for devicetree already exists in VS Code extensions, so the tab should check and generate, not rebuild an editor.

### Cited Findings
- A board needs `board.yml`, a `.dts` and `Kconfig.<board>`; `_defconfig`, `board.cmake` and the Twister `.yaml` are optional. Revisions have their own overlay and defconfig files, with fuzzy matching unless `exact: true`; variants are qualifiers such as `plank@1.0.0/soc1/foo`; an existing board can be extended with `extend:` — [Zephyr board porting](https://docs.zephyrproject.org/latest/hardware/porting/board_porting.html)
- Recommended first steps for devicetree errors: pristine build, DT Doctor (`-DZEPHYR_SCA_VARIANT=dtdoctor`), look at the final `zephyr.dts`; the typical link error `__device_dts_ord_<N>` means a disabled node or a driver not enabled in Kconfig — [Zephyr devicetree troubleshooting](https://docs.zephyrproject.org/latest/build/dts/troubleshooting.html)
- The "IDE for Zephyr" extension pack bundles a Devicetree LSP, Cortex-Debug and CMake support; the main extension has an interactive Kconfig editor — [Zephyr docs](https://docs.zephyrproject.org/latest/develop/tools/ide_for_zephyr_vscode_ext.html)
- Sysbuild builds several images together, supports MCUboot with `SB_CONFIG_BOOTLOADER_MCUBOOT=y`, takes `sysbuild.conf` and per-image `sysbuild/<image>.conf` and `.overlay`, and `west flash` writes all images in order — [Zephyr sysbuild](https://docs.zephyrproject.org/latest/build/sysbuild/index.html)
- Zephyr 4.4 is released and ships with SDK 1.0.1 — [Zephyr 4.4 announcement](https://www.zephyrproject.org/zephyr-rtos-4-4-now-available-wireguard-wi-fi-direct-openrisc-and-more/). Its migration guide changes how `BOARD_QUALIFIERS` is written (no leading slash) — [migration guide 4.4](https://docs.zephyrproject.org/latest/releases/migration-guide-4.4.html); the release notes add merged hex files in sysbuild and a `slot1-partition` snippet — [release notes 4.4](https://docs.zephyrproject.org/latest/releases/release-notes-4.4.html)
- embeddyn today: a packaged Zephyr 4.4 database of boards, SoCs, sensors and displays, or the user's own Zephyr tree: `pc/src/zephyr44_database.py`, `pc/src/zephyr_catalog.py`; overlay and project import: `pc/src/overlay_parser.py`, `pc/src/project_bridge.py`
- `pc/src/overlay_parser.py` recognises MSPM0 macros and `PINCM..._PF_...` names (lines 74 to 76 and 198); no STM32 form was seen in the parts read
- A search of the Python, TypeScript and web sources for `sysbuild` and `edtlib` found nothing; `board.yml` is read, no writer was found

### Inferences

| ID | Improvement | Task it speeds up | Missing today | Effort | Dependencies |
|---|---|---|---|---|---|
| Z1 | "Make a board": a complete hardware model v2 folder from the pin plan, clock tree and board editor, with revisions and `extend:` for a derived board | own hardware, production firmware | board folder writer | M after P1/P2 | Zephyr board porting rules |
| Z2 | Check before writing: run Zephyr's own devicetree tools on the result, show binding errors at the pin or peripheral; optional DT Doctor run | the usual "device not found" and undefined-reference hunts | text generation without validation | M | needs a Zephyr tree; use its Python code from there |
| Z3 | "What did the build really use": open `build/zephyr/zephyr.dts` and `.config`, compare with the plan, mark nodes that are disabled or lost | debugging, taking over an unknown firmware project | import reads source files only | S-M | none |
| Z4 | Boot and update page: flash partitions drawn to scale, MCUboot through sysbuild, slot sizes checked against the image, `sysbuild.conf` and overlays written | field updates | no sysbuild or partition support found | M | MCUboot Apache-2.0; signing keys stay outside the tool |
| Z5 | Snippets and shields: choose existing ones, or save a pin group as a snippet for reuse | variants, test builds | catalog lists boards and sensors | S | Zephyr tree |

- Do not build a devicetree editor or language server; hand over to the VS Code extension with an "open in editor" link.
- Z3 also serves reverse engineering of a firmware project that comes without documentation.

### Gaps
- The search summary called the 4.4 pages on docs.zephyrproject.org a working draft, while the announcement says it is out; check the final guide before coding Z1.
- Which Zephyr releases each devicetree language server supports was not stated in the pages found.
- Whether imports of real STM32 or nRF overlays work was not tested; the parser code suggests they mostly do not.
