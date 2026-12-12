# ATmega and ATtiny (AVR 8-bit) in Renode, debugged with avr-gdb

Build a bare-metal program for an AVR, run it in Renode and debug it with avr-gdb, from a shell or from VS Code
(cortex-debug). The same avr-gdb setup works against a hardware debug server; that path is described below but
**has not been tried on hardware**.

Parts with a Renode platform (`platforms/cpus/microchip/<part>.repl`) and an embeddyn profile
(`embeddyn/agents/mcu_emu/profiles/<part>.json`):

| Family | Parts | Platforms only (no profile) |
|---|---|---|
| classic megaAVR | ATmega328P, ATmega2560, ATmega644P, ATmega1284P | ATmega164P, ATmega324P |
| USB megaAVR | ATmega32U4 | |
| old register map | ATmega16, ATmega32 | |
| megaAVR 0-series | ATmega4809 | ATmega4808, 3209, 3208, 1609, 1608, 809, 808 |

| classic tinyAVR | ATtiny85, ATtiny84A, ATtiny861, ATtiny2313A | 13(A), 24/44/84(A), 25/45, 261/461(A), 861A, 48/88, 87/167, 441/841, 828, 1634, 2313, 4313 |
| reduced core | ATtiny10 | 4/5/9, 20, 40, 102/104 |
| tinyAVR 0/1/2-series | ATtiny202, ATtiny1614, ATtiny3227 | the other 2xx to 32xx parts |

ATmega48/88/8 and ATmega164/324/644 (non-P), 16A/32A run as CPU cores only (no platform file yet).

## Setup

```bash
cp env.sh.example env.sh     # then set the paths in env.sh
```

- **Renode**: a build with the AVR core and models (`RENODE_BIN`, `RENODE_ROOT`).
- **avr-gcc + avr-libc** (`AVR_BIN`): Debian/Ubuntu `gcc-avr avr-libc`, or the toolchain the Arduino AVR core
  installs (`<arduino data>/packages/arduino/tools/avr-gcc/<version>/bin`); no root needed for the latter.
- **ATtiny**: MPLAB XC8's avr-gcc (`AVR_BIN=<xc8>/avr/bin`) and Microchip's unpacked ATtiny device pack
  (`ATTINY_DFP`). `build.sh` and `debug.sh` here take the ATmega parts; for a tiny part use the profile
  (`build_firmware` / `renode_run` of the mcu-emu tools) or Renode's `tools/avr/baremetal/run_tests.py --keep --parts attiny85`.
- **avr-gdb** (`AVR_GDB`): build GDB 15 for AVR without root, outside `/` if that disk is full:

  ```bash
  TARGETS=avr tools/gdb-mcu/build.sh /dev/shm/gdb-mcu     # -> /dev/shm/gdb-mcu/inst/bin/avr-gdb
  ```

  The Arduino toolchain's avr-gdb 7.8 connects and steps, but stops with an internal GDB error on `continue`
  (Renode offers reverse execution, which 7.8 mishandles); it also needs `libncurses.so.5`. Use GDB 15.

## Run and debug

```bash
./build.sh                   # build/firmware.elf: $PROGRAM from Renode's tools/avr/baremetal for $MCU
./debug.sh                   # Renode, halted at the reset vector, GDB server on :3333
./gdb.sh build/firmware.elf -ex "target remote :3333"     # in a second terminal
```

The UART output goes to `build/uart.txt`. In VS Code with cortex-debug, open this folder and press F5
("ATmega (Renode)"): the build and Renode start as tasks, and the session stops in `main`.

What avr-gdb can do against Renode (checked by `tests/agents/test_mcu_emu_avr.py::test_avr_gdb_session` with GDB 15):

- breakpoints in functions and interrupt handlers (`break __vector_11`), `next`, `step`, `stepi`, `x/i $pc`;
- registers `r0`-`r31`, `SREG`, `SP`, `PC2` (`$pc` is the byte address);
- memory as avr-gdb addresses it: program memory at 0x000000 (bytes), data space at 0x800000 + address
  (`x/4xb 0x800100`, `p/x *(unsigned char *)0x800025` is PORTB on the ATmega328P), writes with `set var`;
- watchpoints (`watch`, `rwatch`, `awatch`) on data, stopping right after the accessing instruction.

Not working or not checked:

- `finish` out of an interrupt handler and backtraces through the interrupt entry: GDB takes the interrupted PC as a
  return address; this is how avr-gdb unwinds, not an emulator fault (`stepi` out of `reti` works).
- cortex-debug: the configuration has the right fields (`targetCore: custom`, `servertype: external`,
  `toolchainPrefix: avr`), but it has **not been run in the VS Code UI**; register and memory views of stock
  cortex-debug may assume Cortex-M. Plain avr-gdb is checked.

## Hardware debugging (NOT hardware-verified)

The emulator side and the hardware side meet at the GDB remote protocol: a hardware debug server listens on a TCP
port and the same avr-gdb (`./gdb.sh`) or the second launch configuration connects to it (`localhost:2000`).
None of this has been run against a real board in embeddyn.

| Interface | Parts | Server |
|---|---|---|
| debugWIRE (RESET pin, DWEN fuse) | ATmega48/88/168/328(P) | dw-gdbserver / pyavrocd with an Atmel-ICE, PICkit 4, SNAP or a dw-link Arduino |
| JTAG | ATmega16/32/644P/1284P/2560, ATmega32U4 | AVaRICE with JTAGICE mkII / Atmel-ICE; pyavrocd |
| UPDI | megaAVR 0-series, tinyAVR 0/1/2-series | pyavrocd (check its documentation for UPDI) |
| debugWIRE, JTAG, UPDI | all of the above and the classic tinyAVR parts | embeddyn's OpenOCD fork: target type `avr8` |

**OpenOCD (native, no avrdude bridge).** The fork has a target type `avr8` that debugs through EDBG
CMSIS-DAP probes (Atmel-ICE, nEDBG Curiosity, PICkit 4 or SNAP in AVR mode) and serves avr-gdb itself:

```bash
# Atmel-ICE by default; AVR8_PID picks another probe
openocd -f interface/microchip/avr8-edbg.cfg -c "set AVR8_DEVICE ATmega328P" -f target/microchip/avr8.cfg
```

`avr8-serialupdi.cfg` uses a USB-UART adapter on the UPDI pin. It reads, writes and erases memory but cannot halt, step
or set breakpoints: Microchip does not publish the UPDI debug registers. A PICkit 4 in its PIC mode is **not** supported.
The target was checked only against a virtual probe in front of Renode, never on hardware. Details and the list of
checks: `docs/targets/microchip_avr_support.md` in the OpenOCD tree.

The reduced-core parts (ATtiny4/5/9/10/20/40/102/104) have no on-chip debugger; they can only be programmed (TPI).

Before using debugWIRE: enabling DWEN turns the RESET pin into the debug line and ISP stops working until the
debugger disables it again; keep a way to leave debugWIRE mode. Programming only (no debugging) works with
avrdude, which embeddyn's OpenOCD fork bridges to (`docs/programmers/avrdude.md` there).

## Emulation coverage and gaps

Renode models (tools/avr/README.md in the Renode tree has the details): AVRe/AVRe+/AVRxt core with
instruction cycle counts, interrupts with priorities and the sleep instruction, GPIO with pull-ups, external and
pin-change interrupts, 8/16-bit timers with PWM outputs and input capture, USART with frame timing, SPI, TWI
master, ADC (`adc SetVoltage <channel> <volts>`), EEPROM, watchdog (interrupt and reset). The test programs in
Renode's `tools/avr/baremetal` (blink, uart_echo, timer_irq, adc, eeprom, extint, twi_spi, watchdog) pass on all
parts with a profile (`run_tests.py`), and `tools/avr/compare_sim.py` compares the core with GDB's AVR simulator
step by step.

Gaps:

- Analog comparator, debugWIRE/OCD registers, fuses and lock bits, boot loader section protection (SPM runs),
  USB on the ATmega32U4 is a device model for Arduino's CDC serial, not a general USB stack.
- ATmega16/32: the old shared registers are emulated by forwarding (UBRRH/UCSRC by URSEL; the double read of
  UCSRC is not modelled), PINx writes do not toggle (correct for these parts), no asynchronous Timer2 crystal.
- 0-series: watchdog window mode and the configuration change protection (CCP) timing are not modelled; event
  system, CCL, RTC/PIT, CRCSCAN and the analog comparator exist as register storage only. avr-libc 2.0's `wdt_enable(WDTO_15MS)` writes 0
  (watchdog off) on the 0-series: use `_PROTECTED_WRITE(WDT.CTRLA, WDT_PERIOD_16CLK_gc)`.
