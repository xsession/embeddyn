# Checks made by the coordinator (22 December 2026, commit 72097aa9)

## Defects confirmed
1. Pins, Zephyr overlay: generator run in memory for `stm32l476_lqfp64` and `nrf52840_qfn48`; both give
   `mspm0-pinctrl.h` and `MSP_PINMUX(...)`, and the target is still marked buildable.
   `externals/pin_configurator/src/dts_generator.py`: `_zephyr_header`, `_zephyr_pinmux_expr` (only RP2040 is told apart).
2. Pins, STM32 clock: `_compute_stm32` in `src/clock_registry.py` multiplies without any range check (source read).
3. Monitor: `embeddyn/local/store.py`, `query_telemetry`: `ORDER BY ts LIMIT ?`, so a too long window loses its NEWEST points (source read).
4. Logs: `embeddyn/local/emulation.py` line 147 stores every stderr line as ERROR (source read).
5. Debug probe: `externals/openocd/gui/src/data/commandLibrary.ts`: `profile 0x00000000 0x00001000`; OpenOCD wants
   `profile seconds filename [start end]`, so 4096 seconds into a file called 0x00001000... or an error (source read, not run).
6. Debug probe: `RttTracePage.tsx` default `tpiu config internal uart off 2000000`: the parser takes `uart` as the output name and
   then rejects `off` (source read, not run). The `external` variant parses.
7. Harness: `embeddyn/mechatronics/gui/harness.py` has no current, voltage or fuse field, RouteCore's `netlist.mjs` line 37 accepts them.
8. RF/EMC: "Mask clear" from 3 dB margin (`gui/static/studio.js` line 542).

## Cyber Resilience Act (Commission pages, last updated 23 November 2026)
- https://digital-strategy.ec.europa.eu/en/policies/cra-reporting : reporting of actively exploited vulnerabilities and severe incidents
  as of 11 September 2026; Single Reporting Platform operational since then.
- https://digital-strategy.ec.europa.eu/en/policies/cyber-resilience-act : main obligations from 11 December 2027. No postponement mentioned.
- NOT stated on these two pages: that reporting covers products already on the market. production.md has its own source for this; say how strong it is.

## Firmware RE (added later)
9. `infer_architecture()` in `embeddyn/local/firmware.py`: called with the ELF names; EM_RISCV, EM_386, EM_X86_64 and EM_PPC give None
   (EM_ARM, EM_AARCH64 and EM_MIPS work). Confirmed by running it.
10. Raw images: disassembly starts at address 0, so the vector table is shown as instructions, and it stops at the first bytes that are no
    instruction (no skipping). It therefore depends on the image: a table that happens to decode reaches the code, a table with an
    undecodable word (for example 0xFFFFFFFF) does not. Describe it with this condition, not as happening always. Confirmed by running it.
