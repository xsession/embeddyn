# Agent kit: full MCU emulation with Hermes

The workflow in [Emulate a real product end to end](emulate-a-product.md) brought a dsPIC30F5011
into Renode in full:
- CPU core;
- differential tests against the vendor simulator;
- tlib integration;
- every peripheral;
- firmware tests;
- the real product firmware.

The agent kit packages that workflow so that an agent running a 27B-class open model in
[Hermes Agent](https://hermes-agent.nousresearch.com/docs) can repeat it for other MCUs.

* **Skills** (`agents/hermes/skills/embedded-emulation/`, agentskills.io format):
  - eleven procedural skills: one per phase, plus adding a target and adding a sensor chip, each with *When to Use*, *Procedure*, *Pitfalls* and
    *Verification*;
  - templates (MCU profile, core header, native runner, C# SFR base, test firmware);
  - worked examples from the dsPIC30 work.
* **MCP server** `mcu-emu` (`embeddyn/agents/mcu_emu/`, standard library only): 17 deterministic
  tools.
  - Register maps from C headers, linker scripts or CMSIS-SVD; vector order; SFR coverage of a
    platform.
  - Firmware build and HEX images; disassembly.
  - Renode build, platform check, headless runs with stimuli, reads and UART capture; PC hot spots.
  - Trace conversion and step-by-step comparison.
  - Peripheral skeleton generation.
  - Privacy scan.

  Every tool returns short JSON with `ok`, so the model calls a tool instead of parsing vendor
  files or logs.
* **MCU profiles** (`embeddyn/agents/mcu_emu/profiles/`): toolchain, files, image layout and
  Renode platform per MCU. They cover the dsPIC30F5011, dsPIC33FJ128MC802, dsPIC33FJ128MC804, dsPIC33EP512GP806 and dsPIC33EP128GM604 (XC16), the
  TMS320F28069 (TI cl2000, `"style": "ti"`: one compile-and-link call, the ELF loaded with
  `cpu LoadTIProgram`, dis2000 for disassembly), the MSPM0G3507 and MSPM0C1103 (GNU Arm with
  the MSPM0 SDK headers, startup file, linker script and DriverLib), the F28M35H52C1 Concerto as two
  profiles on one dual-core platform (`f28m35h52c1_m3`, GNU Arm; `f28m35h52c1_c28`, TI cl2000; pass both
  load commands to `renode_run` and name the CPU with `cpu`), the RP2040 (GNU Arm, both Cortex-M0+
  cores; `build_firmware` makes bare-metal programs with the start-up in the Renode tree, Pico SDK
  programs build with CMake; load the behavioural boot ROM `tools/rp2040/bootrom/rp2040_bootrom.elf`
  before the program), the nRF51822 (GNU Arm with the nRF5 SDK 12.3 MDK; run with a 10 us quantum; load the
  S130 SoftDevice HEX too for SoftDevice applications), the ESP8266 (xtensa-lx106-elf GCC; bare-metal programs load
  directly, ESP8266_RTOS_SDK applications boot from a flash image through the behavioural boot ROM
  `tools/esp8266/bootrom/esp8266_bootrom.elf`), the classic ESP32 (`esp32`: Arduino-ESP32 / ESP-IDF images boot
  on both cores from a 4 MB flash image through the behavioural boot ROM `tools/esp32/bootrom/esp32_bootrom.elf`,
  loaded with `spi1.flash LoadImage @image 0`; the LilyGO T-Beam V1.1 board adds the SX1278 LoRa radio, AXP192,
  NEO-6M GPS and SSD1306, and runs the Meshtastic release image), the MPC5200B (`mpc5200b`: Bootlin
  powerpc-e300c3 GCC; bare-metal programs run from flash at 0xFFF00000 with the start-up in
  `tools/mpc5200/tests/`; the phyCORE-MPC5200B-tiny board boots U-Boot 2017.05 and Linux 6.6 with the
  console on `psc3`), the DSP56303 and DSP56362 24-bit DSPs (`dsp56303`, `dsp56362`, `"style": "asm56"`:
  the assembler `tools/dsp56300/asm56.py` in the Renode tree writes one image per memory space, P, X and Y,
  and the load commands; HI08/HDI08 host port, SCI, ESSI/ESAI audio ports and timers), the MC68331 (`mc68331`:
  CPU32 core, any GNU m68k GCC with `-mcpu=cpu32`, the start-up and register header in `tools/cpu32/tests/`; SIM
  with the PIT and interrupt arbitration, GPT, QSM with SCI and QSPI), the ATmega328P, ATmega32U4, ATmega2560,
  ATmega644P, ATmega1284P, ATmega16, ATmega32 and ATmega4809 (`atmega*`: avr-gcc/avr-libc in `AVR_BIN`, the test
  programs and `avr_test.h` in `tools/avr/baremetal/`; data symbols are read at 0x800000 + address; avr-gdb debugging
  in `examples/avr/`), the ATtiny85, ATtiny84A, ATtiny861, ATtiny2313A, ATtiny10, ATtiny202, ATtiny1614 and
  ATtiny3227 (`attiny*`: XC8's avr-gcc in `AVR_BIN` and Microchip's ATtiny device pack in `ATTINY_DFP`), plus an STM32L476 example for
  SVD-described parts. Add your own in `$MCU_EMU_PROFILES`.

## Install

```bash
agents/hermes/install.sh
```

Then merge `agents/hermes/config.example.yaml` into `~/.hermes/config.yaml` and run
`hermes mcp test mcu_emu`. The kit was checked with Hermes Agent v0.23.2: the server connects and
its 17 tools are discovered, and the eleven skills are listed and enabled.

## Using it

Start with `/mcu-emulation-workflow`, then load the skill of the current phase. Run one phase per
session, and end each session with a written status. Details and model advice are in
`agents/hermes/README.md`.

To build and run *projects* with an agent, use the other kit: [the Lab's tools for agents](agent-kit-lab.md).

## Tests

`tests/agents/test_mcu_emu.py` covers:
- the MCP protocol over stdio;
- extraction from synthetic header, linker-script and SVD fixtures;
- HEX images;
- trace comparison;
- the privacy scan;
- skeleton generation.

With `XC16_BIN`, `RENODE_BIN` and `RENODE_ROOT` set, it also builds the dsPIC30 smoke firmware and
runs it in Renode.
