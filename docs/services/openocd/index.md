# OpenOCD documentation

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openocd/docs/index.md. Do not edit here. -->
!!! info "This page belongs to OpenOCD and debug extensions"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/index.md`](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/index.md). To change it, change it there.


OpenOCD is the program between your debugger and your chip: it drives a JTAG or SWD probe, flashes
firmware, and serves GDB. This is the `xsession/openocd` fork. It is for embedded developers who need the
probes and chips below, or who want a graphical front end instead of typed commands.

What the fork adds to upstream OpenOCD:

- **OpenOCD Studio**: a graphical front end (browser or desktop window) that finds your probe, identifies
  the chip, launches OpenOCD, and flashes and debugs with buttons.
- **TI**: C2000 (C28x) targets, the dual-core F28M35x, MSPM0C1103/C1104, XDS100v2/v3 probes.
- **Microchip**: PICkit 2/3/4 and ICD 4 programming, native dsPIC30F debugging, AVR8 targets.
- **SVD files** for the added chips, and importers that write a VS Code debug setup for MPLAB X, Code
  Composer Studio and STM32 projects.
- **Packages** for Linux, Windows and macOS, built with Docker and CI.

Licence: GPL-2.0-or-later (see `COPYING`).

## Start here

1. [From probe to debug with OpenOCD Studio](studio-getting-started.md): plug in a probe, flash, halt and
   step, in ten minutes.
2. [Studio pages and files](studio-pages.md): what every page does, start commands, ports, links.
3. [Troubleshooting a debug session](studio-troubleshooting.md): the error messages and their fixes.
4. [First session on the command line](usage-first-session.md): the same without the Studio.

To build OpenOCD itself, see [Getting started](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/getting_started/overview.md). The authoritative OpenOCD
command and protocol manual remains the upstream-compatible [Texinfo manual](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/reference/legacy_manual.md).

## Build and deployment

- [Prerequisites](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/getting_started/prerequisites.md)
- [Quick start](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/getting_started/quickstart.md)
- [Docker packaging](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/deployment/docker_packaging.md)
- [Build troubleshooting](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/deployment/troubleshooting.md)
- [CI](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/deployment/ci.md)

## Embedded development

- [Configuration model](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/usage/configuration.md)
- [First session](usage-first-session.md)
- [Debuggers](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/usage/debuggers.md)
- [Support matrix](reference-support-matrix.md)

## Architecture and maintenance

- [C4 architecture overview](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/architecture/index.md)
- [Source map for contributors](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/architecture/source_map.md)
- [Build and release architecture](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/architecture/build_and_release.md)
- [Repository layout](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/repository_layout.md)
- [Adding a vendor, MCU, or programmer](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/adding_new_vendor_mcu_programmer.md)
- [Native non-ARM debug/flash porting guide](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/usage/native_debug_porting_guide.md)

## TI targets and probes

- [TMS320 family support](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/targets/ti_tms320_family_support.md)
- [C2000 support](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/targets/ti_c2000_support.md)
- [MSPM0C1103 support](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/targets/ti_mspm0c1103.md)
- [MSPM0C1104 support](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/targets/ti_mspm0c1104.md)
- [TI XDS100 programmer support](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/programmers/ti_xds100.md)
- [TI debug adapter support](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/ti_debug_adapters.md)
- [TI XDS110 usage](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/usage/xds110.md)
- [VS Code dual-core F28M35x debugging](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/usage/vscode_f28m35x_dual_core.md)
- [TMS320F28M35x debug findings](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/usage/tms320f28m35x_debug_findings.md)
- [Repo debug-server wrappers](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/debug_server_wrappers.md)
- [TI C2000 toolchain source](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/source_catalog.md)

## Microchip programmers
- [dsPIC support](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/targets/microchip_dspic_support.md)
- [AVR support](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/targets/microchip_avr_support.md)

- [PICkit 2/3/4 and ICD 4 integration](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/programmers/microchip_pickit_icd.md)
- [Microchip MDB GDB facade](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/usage/microchip_mdb_gdb_facade.md)
- [AVRDUDE programmer bridge](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/programmers/avrdude.md)
- [Microchip feature base](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/microchip_feature_base.md)

## Repository merge

- [Repository layout and ownership](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/repository_layout.md)
- [OpenOCD university course](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/openocd_course/readme.md)
- [Source catalog](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/source_catalog.md)
- [Adding a new vendor, MCU, and programmer](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/adding_new_vendor_mcu_programmer.md)
- [Zephyr-style support organization](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/zephyr_style_support_organization.md)
- [Vendor audit phased checklist](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/vendor_audit_phased_checklist.md)
- [TI vendor audit phase 1 triage](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/vendor_audit_phase1_ti_triage.md)
- [TI vendor audit phase 2 config result](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/vendor_audit_phase2_ti_config.md)
- [TI vendor audit phase 3 programmer result](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/vendor_audit_phase3_ti_programmer.md)
- [TI vendor audit phase 4 target attach result](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/vendor_audit_phase4_ti_target_attach.md)
- [TI vendor audit phase 5 flash result](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/vendor_audit_phase5_ti_flash_support.md)
- [TI vendor audit phase 6 board examples result](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/vendor_audit_phase6_ti_board_examples.md)
- [TI vendor audit phase 7 build regression result](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/vendor_audit_phase7_ti_build_regression.md)
- [TI vendor audit phase 8 documentation status](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/vendor_audit_phase8_ti_documentation_status.md)
- [Vendor audit phase 9 AVRDUDE and support index](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/vendor_audit_phase9_avrdude_support_index.md)
- [Vendor audit phase 10 backend and hardware queue](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/vendor_audit_phase10_backend_hardware_queue.md)
- [Vendor audit phase 11 support validation tooling](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/vendor_audit_phase11_support_validation_tooling.md)
- [AVRDUDE integration audit](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/avrdude_integration_audit.md)
- [OpenOCD vendor fork audit](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/openocd_vendor_fork_audit.md)
- [Unified feature manifest](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/merge_manifest.md)

## Development records

- [OpenOCD integration chat record - 2026-07-17](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/chat_record_2026_07_17.md)
- [XDS100v2 / LAUNCHXL-F28069M chat record - 2026-07-21](https://github.com/xsession/openocd/blob/5f640412678de781ff447626cb5c516185e22212/docs/development/chat_record_2026_07_21.md)
