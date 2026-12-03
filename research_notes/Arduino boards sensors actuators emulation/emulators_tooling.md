# Arduino emulators and headless sketch tooling (state as of 2026-11)

Scope: what simavr, Wokwi (avr8js, rp2040js, ESP32, parts catalogue, diagram.json, wokwi-cli), QEMU qemu-system-avr, SimulIDE, Tinkercad Circuits, PICSimLab and upstream Renode model. Also how to build Arduino sketches headlessly (arduino-cli), and which official examples make good regression tests.

Note on the local tree: the user's merged Renode tree (`/media/riko/model_store/renode-merge/renode`, custom fork merged with v1.17.1) contains AVR, dsPIC33, PIC, STM8, MCS51 and C2000 cores. It also has extra repls (arduino_nano, arduino_mega_2560, arduino_leonardo, arduino_nano_every, atmega328p/2560/32u4, rp2040, esp32c3/c6/h2). These are not upstream. The upstream status is listed separately below.

## Q1: Which boards and parts does Wokwi support, and how are parts specified? (Also simavr, QEMU, SimulIDE, Tinkercad, PICSimLab)

### Takeaway
Wokwi is the broadest Arduino-class simulator. It covers ATmega328P (Uno/Nano), ATmega2560 (Mega), ATtiny85, the ESP32 family, a few STM32 parts and RP2040/RP2350, plus about 70 parts. Wokwi does not support SAMD21 or nRF52840. Parts are listed in `diagram.json` as `{id, type: "wokwi-xxx", attrs}` with `"part:pin"` connection pairs.
The open-source simulators model much less: simavr (AVR, GPL-3.0), QEMU (4 Arduino AVR machines with USART and 16-bit timers only), SimulIDE (GPL-3.0, AVR via simavr), and PICSimLab (GPL-2.0, Uno/Nano/Mega via simavr, plus Blue Pill and ESP32 via QEMU).

### Cited Findings
**Wokwi boards**
- Wokwi hardware list:
  - AVR: ATmega328P (Arduino Uno, Arduino Nano), ATmega2560 (Arduino Mega), ATtiny85.
  - ESP32 Xtensa: ESP32, ESP32-S2, ESP32-S3.
  - ESP32 RISC-V: C3, C6, C61, H2.
  - Beta: ESP32-C5, ESP32-P4, ESP32-S31.
  - STM32: STM32C031, STM32L031, STM32F103C8 (Blue Pill).
  - Raspberry Pi: RP2040 (Pico, Pico W), RP2350 (Pico 2, Pico 2 W).
  - Source: [Wokwi supported hardware](https://docs.wokwi.com/getting-started/supported-hardware)
- SAMD21 (Zero, MKR, Nano 33 IoT), nRF52840 (Nano 33 BLE) and RA4M1 (Uno R4) do not appear in Wokwi's hardware list. — [Wokwi supported hardware](https://docs.wokwi.com/getting-started/supported-hardware)

**Wokwi parts**, all from [Wokwi supported hardware](https://docs.wokwi.com/getting-started/supported-hardware):
- Sensors: HC-SR04, DHT22, DS1307 RTC, PIR, NTC thermistor, DS18B20, BMP180, MPU6050, photoresistor (LDR), MQ2 gas, HX711 load cell, MFRC522 RFID.
- Inputs: pushbutton (12 mm and 6 mm), slide switch, DIP switch 8, 4x4 keypad, analog joystick, potentiometer, slide potentiometer, KY-040 rotary encoder.
- LEDs: LED, RGB LED, LED bar graph, WS2812 (single, ring, strip, matrix), NeoPixel Meter, NLSF595.
- Displays: LCD1602, LCD2004 (both I2C/parallel), Nokia 5110, ILI9341 (with and without touch), SSD1306, SH1107, MAX7219 matrix, 7-segment, TM1637, 2.9" e-paper, PAL TV.
- Motors: servo, bipolar stepper, biaxial stepper, A4988 driver.
- IR: IR receiver and IR remote.
- Logic: gates, MUX, flip-flops, 74HC595, 74HC165.
- Other: resistor, buzzer, clock generator, relay module, DPDT relay, breadboards, logic analyzer, microSD card.
- Part type names use the prefix `wokwi-` (e.g. `wokwi-led`, `wokwi-pushbutton`). Some board-like parts use `board-` (e.g. `board-ssd1306`, `board-pi-pico-2`).

**diagram.json format**, from [Wokwi diagram.json format](https://docs.wokwi.com/diagram-format):
- Top-level fields: `version: 1`, `author`, `editor: "wokwi"`, `parts[]`, `connections[]`, and optional `serialMonitor`.
- Each part has `id` (unique; duplicates break the simulation), `type`, `left`/`top`, `attrs` (e.g. `{"color":"red"}`), `rotate` and `hide`.
- Each connection is `["src:pin", "dst:pin", color, [routing]]`, e.g. `["led1:C","uno:GND.1","black",["v20"]]`.

**Wokwi CI and wokwi-cli**
- The simulation runs in Wokwi's cloud, not locally. The CLI uploads the firmware and streams serial output back. The server is stateless and deletes the firmware afterwards. — [Wokwi CI getting started](https://docs.wokwi.com/wokwi-ci/getting-started)
- Quota of simulated minutes per rolling 30 days: Free 50, Hobby 200, Hobby+ 500, Pro 2000. Max wall-clock time per CI session: 5 min (Free/Hobby), 10 min (Hobby+), 50 min (Pro). — [Wokwi CI getting started](https://docs.wokwi.com/wokwi-ci/getting-started)
- wokwi-cli details, from the [wokwi-cli README](https://github.com/wokwi/wokwi-cli):
  - Needs `WOKWI_CLI_TOKEN` and a `wokwi.toml` with `firmware=` and `elf=`.
  - Flags: `--expect-text`, `--timeout` (default 30 s of simulation), `--vcd-file` (logic-analyzer VCD), `--coverage-file` (instruction coverage), `--gdb-server-port`, SD-card preload and write-back, diagram linting, and an MCP server.
  - Custom chips compile to WASM via WASI-SDK.
- Automation scenarios (alpha) are YAML files with `steps:`. Step types: `delay`, `set-control` (part-id/name/value), `expect-pin`, `wait-serial`, `write-serial`, `take-screenshot` (save-to/compare-with), and touch steps. Run with `wokwi-cli . --scenario x.yaml`. — [Wokwi automation scenarios](https://docs.wokwi.com/wokwi-ci/automation-scenarios)
- avr8js and rp2040js (Wokwi's open-source CPU cores) are MIT-licensed and still active (rp2040js last pushed 2026-11-14, avr8js 2026-08-31). — GitHub API for [wokwi/avr8js](https://github.com/wokwi/avr8js) and [wokwi/rp2040js](https://github.com/wokwi/rp2040js)

**simavr**, from [simavr GitHub](https://github.com/buserror/simavr):
- GPL-3.0.
- Cores: ATmega48/88/168/328, 164/324/644, 8/16/32, 128/1280/1281/2560, 162, 169, 16M1, 128rf1, AT90USB162 (USB), ATtiny13/2313/25/45/85/44/84.
- Peripherals: EEPROM, watchdog, GPIO with pin-change interrupts, 8- and 16-bit timers, UART, SPI master/slave, I2C master/slave, external interrupts, ADC, self-programming.
- Tooling: full gdb support and VCD tracing, which firmware can declare. Example boards include an HD44780 LCD.
- simavr is the default debugger for AVR in PlatformIO and is integrated with PyAvrOCD for Arduino IDE 2.
- The repo is active (last push 2026-11-19, per the GitHub API).

**QEMU**
- `qemu-system-avr` has 4 machines: `arduino-duemilanove` (ATmega168), `arduino-uno` (ATmega328P), `arduino-mega` (ATmega1280) and `arduino-mega-2560-v3` (ATmega2560), all at 16 MHz. — [QEMU hw/avr/arduino.c](https://gitlab.com/qemu-project/qemu/-/raw/master/hw/avr/arduino.c)
- Only USART and 16-bit timer are modelled. Usage: `-M mega2560 -bios demo.elf -nographic -serial tcp::5678,server=on,wait=off`. gdb via `-s -S`. — [QEMU AVR docs](https://www.qemu.org/docs/master/system/target-avr.html)

**SimulIDE**
- GPLv3. Simulates PIC, AVR and Arduino. AVR uses simavr and PIC uses gpsim. Includes oscilloscope, serial monitor and analog/digital components. — [Flathub SimulIDE](https://flathub.org/apps/com.simulide.simulide); [AlternativeTo](https://alternativeto.net/software/simulide/about)

**PICSimLab**
- GPL-2.0.
- Backends: picsim, a modified simavr, a modified uCsim, gpsim, qemu-stm32 and qemu-esp32. — [PICSimLab GitHub](https://github.com/lcgamboa/picsimlab)
- 21 boards, including Arduino Uno, Nano and Mega, Blue Pill, ESP32-DevKitC and ESP32-C3-DevKitC-02. — [PICSimLab boards docs](https://lcgamboa.github.io/picsimlab_docs/stable/Boards.html)
- Parts include LEDs, buttons, W5500 Ethernet and ILI9340 touch TFT. — [PICSimLab GitHub](https://github.com/lcgamboa/picsimlab)

**Tinkercad Circuits** (closed-source, browser only)
- Third-party sources say it supports only the Arduino Uno (plus ATtiny and micro:bit, from my own knowledge rather than a source), about 9 libraries, and no smart LEDs (FastLED). It is strong on analog circuits and logic ICs. These sources date from 2022–2024 and I found no official Autodesk 2025 list. — [Hackster comparison](https://www.hackster.io/Hack-star-Arduino/tinkercad-versus-wokwi-arduino-simulator-2022-5ab08d); [Arduino forum (Koepel)](https://forum.arduino.cc/t/virtual-online-arduino-and-esp32-simulator-wokwi-arduino-simulator-features/698481/3)

### Inferences
- Wokwi's parts list is a practical "target parts catalogue" for Renode Arduino support. The parts most used in examples (LED, button, potentiometer, servo, LCD1602 I2C, SSD1306, DHT22, HC-SR04, MPU6050, DS18B20, WS2812, 74HC595) are the minimum set to cover.
- A `diagram.json` importer (parts plus `part:pin` connections mapped to Renode repl `gpio -> part` lines) would let Renode reuse thousands of public Wokwi projects as test fixtures.
- The wokwi-cli flags `--expect-text`, `--timeout` and `--scenario` are the de facto UX for headless Arduino tests. Renode Robot keywords (`Wait For Line On Uart`, `Assert LED State`) map onto them directly.
- Wokwi CI is cloud-only and quota-limited, so a local Renode equivalent fills a real gap for air-gapped or high-volume CI.
- simavr and QEMU are GPL. Copying their peripheral code into Renode (MIT) is not allowed, but reading them as behavioural references is fine. avr8js and rp2040js are MIT and could be ported with attribution.

### Gaps
- No official current Tinkercad component or board list was found.
- The exact SimulIDE 1.1.x MCU list was not found (only "PIC, AVR, Arduino").
- PICSimLab's board-to-backend mapping is only in a figure.
- Wokwi's `serialMonitor` attribute details and the full `wokwi.toml` schema were not fetched (they are on docs.wokwi.com/vscode/project-config).
- Wokwi SAMD support: none listed. I did not check for a roadmap.

## Q2: Upstream Renode status for AVR, SAMD21, RA4M1, nRF52840, RP2040, ESP32-S3 and STM32H7 (releases 1.15–1.17.1)

### Takeaway
Upstream Renode (master, Nov 2026) has 3 Arduino boards:
- `arduino_nano_33_ble` (nRF52840 + LSM9DS1 + ArduCAM)
- `arduino_uno_r4_minima` (RA4M1, CPU repl only, no sensors)
- `arduino_101-shield`

Upstream has no AVR core or AVR platforms, no RP2040 platform, and no ESP32/ESP32-S3 platform. SAMD21 (J17D), STM32H7 and nRF52840 have growing peripheral sets. Arduino-specific AVR, RP2040 and ESP32 support exists only in the user's fork.

### Cited Findings
**Upstream platform tree and cores**
- An upstream `renode/renode` master tree search for arduino/avr/atmega/rp2040/samd/ra4m1/esp32/nrf52840/stm32h7 returns only:
  - Boards: `boards/arduino_101-shield.repl`, `arduino_nano_33_ble.repl`, `arduino_uno_r4_minima.repl`, `nrf52840dk_nrf52840.repl`, `stm32h747-disco.repl`, `stm32h7_renode_reference_platform.repl`.
  - CPUs: `cpus/atsamd21j17d-aft.repl`, `atsamd51g19a.repl`, `nrf52840.repl`, `renesas-r7fa4m1a.repl`, `stm32h7.repl`, `stm32h743.repl`, `stm32h747.repl`, `stm32h753.repl`.
  - Source: [GitHub API tree renode/renode master](https://api.github.com/repos/renode/renode/git/trees/master?recursive=1) (queried 2026-11-27)
- The upstream `renode-infrastructure` `src/Emulator/Cores` has: ARM-Ethos, ARMv7Experimental, Arm-M, Arm, Arm64, Common, Debug, KVM, PowerPC, RiscV, Sparc, X86, Xtensa, tlib, virt. It has no AVR. — [GitHub API renode-infrastructure](https://api.github.com/repos/renode/renode-infrastructure/contents/src/Emulator/Cores)

**Arduino boards in upstream Renode**
- `arduino_nano_33_ble.repl` contents: `using nrf52840.repl`, an ArduCAMMini2MPPlus on spi2/twi0 0x30, LSM9DS1_IMU at twi0 0x6b, LSM9DS1_Magnetic at twi0 0x1e, and RGB LEDs on gpio0 pins 24, 16 and 6. — [arduino_nano_33_ble.repl](https://raw.githubusercontent.com/renode/renode/master/platforms/boards/arduino_nano_33_ble.repl)
- Renode's Arduino IDE integration (`scripts/complex/arduino_nano`) has these limits:
  - An `ArduinoLoader` USB/IP device emulates the SAM-BA bootloader ("Arduino Bootloader (SAM-BA extended) 2.0"), so the IDE can upload to a Nano 33 BLE.
  - The README says USB serial is "not currently supported in Renode". The TFLite sample must be patched so that `Serial` becomes `Serial1` (UART0).
  - Uploading needs sudo for `usbip attach`.
  - Sources: [README](https://raw.githubusercontent.com/renode/renode/master/scripts/complex/arduino_nano/README.rst); [ArduinoLoader.cs](https://raw.githubusercontent.com/renode/renode/master/src/Renode/Integrations/ArduinoLoader.cs)
- `arduino_uno_r4_minima.repl` is only `using renesas-r7fa4m1a.repl`. Its demo script runs a Zephyr shell on `sci2`, not an Arduino-core sketch. — [repl](https://raw.githubusercontent.com/renode/renode/master/platforms/boards/arduino_uno_r4_minima.repl); [resc](https://raw.githubusercontent.com/renode/renode/master/scripts/single-node/arduino_uno_r4_minima.resc)

**Release notes**, all from the [GitHub releases API renode/renode](https://api.github.com/repos/renode/renode/releases):
- 1.15.0 (2024-03-18): added the Arduino Uno R4 Minima platform (R7FA4M1A), EK-RA2E1, CK-RA6M5, EK-RA8M1, Nucleo H753ZI and the BME280 sensor.
- 1.15.1 (2024-06-14):
  - Improved R7FA4M1A and other RA SoCs.
  - Sensors added: ICM20948, SHT45, ZMOD4410/4510, AK09916/AK09918.
  - STM32H7 CRYPTO and QuadSPI.
- 1.15.2 (2024-08-19): nRF52840 CLOCK and SAMD20 UART. Virtual time precision became 1 ns.
- 1.15.3 (2024-09-18): Zephyr mode for Xtensa and others.
- 1.16.0 (2025-08-03): Atmel SAMD21J17D with SAMD21 GPIO, I2C, RTC and Timer; ESP32 UART; nRF52840 UART; Renesas RA GPT.
- 1.16.1 (2026-02-16): experimental Xtensa assembler/disassembler, ADXL345, Renesas RA* GPIO and SCI, STM32H7 Flash and WWDG.
- 1.17.0 (2026-09-07):
  - nRF52840 GPIO tasks/events, I2C, I2S, PDM, SPI, UART.
  - STM32H7 ADC, QuadSPI, RCC.
  - Sensors: LSM6DSO, IIS2MDC, INA228, LPS25HB, VEML7700, AD56x1 DAC.
- 1.17.1 (2026-11-23):
  - Xtensa LX7 decoding tables, described as "laying the groundwork for ESP32-S2 and ESP32-S3 support".
  - ESP32 RTC, SPI, Timer Group and USB-Serial-JTAG; ESP32-S3 external memory.
  - STM32H7 Renode Reference Platform.
  - LSM6DSO interrupts, ADXL372.
  - Fixed an nRF52840 GPIO input crash.
- RP2040 does not appear in any 1.15–1.17.1 release note. — [GitHub releases API](https://api.github.com/repos/renode/renode/releases)
- Earlier history: nRF52840 has basic support since 1.10. The Arduino Nano 33 BLE Sense came in 1.12 (2021, TFLite Micro work with Google). — [Zephyr project blog via search](https://www.zephyrproject.org/initial-bluetooth-support-for-nrf52840-in-renode/); [Antmicro blog](https://antmicro.com/blog/2022/04/developing-and-testing-ble-on-nrf52840-with-renode-and-zephyr/)

### Inferences
- For "full Arduino support", upstream Renode covers only:
  - Nano 33 BLE (nRF52840): good peripheral coverage by 1.17, but no USB CDC, so sketches that use `Serial` (USB) print nothing.
  - Uno R4 Minima (RA4M1): SCI/GPIO/GPT, but Arduino `Serial` there is also USB and only `Serial1` uses SCI. This Serial mapping is from my knowledge of the Renesas core, not verified here.
- Upstream has nothing for the classic AVR boards (Uno, Nano, Mega), which are the most-used Arduino boards. The user's fork already has an AVR core and atmega328p/2560/32u4 repls, which is a differentiator.
- Upstream has no SAMD21 board repl for the Zero, MKR or Nano 33 IoT, only the `atsamd21j17d-aft` CPU. The SAMD21G18A variant would need a new repl, reusing the 1.16 SAMD21 GPIO/I2C/RTC/Timer models.
- An Arduino-USB-CDC model (nRF52840 USBD, RA4M1 USBFS, SAMD21 USB, RP2040 USB) is the single biggest blocker. Without it, unmodified examples on native-USB boards produce no Serial output.
- ESP32-S3 in upstream is still groundwork (LX7 decoding plus some peripherals) with no board platform. Running an Arduino-ESP32 sketch would also need the ROM, the cache/MMU and the 2nd-stage bootloader handling.

### Gaps
- I did not verify whether upstream has an open PR or branch for RP2040, AVR or ESP32-S3 boards.
- The third-party `renode-rp2040` project status was not checked.
- Which Arduino `Serial` instance maps to which UART on each board was not verified from core source in this session.

## Q3: arduino-cli usage offline/air-gapped (cache locations, version pinning, toolchain sizes, FQBNs)

### Takeaway
arduino-cli keeps everything under `directories.data` (`~/.arduino15`): indexes, `packages/<vendor>/hardware|tools`, and `staging/` with downloaded archives. Libraries go under `directories.user/libraries` (`~/Arduino`). All of these can be relocated with `ARDUINO_DIRECTORIES_*` env vars. The air-gapped recipe is to pre-populate `staging/` or the whole data dir.

Versions are pinned with `core install arduino:avr@1.8.8` or a `sketch.yaml` profile. Compressed download sizes:

| Toolchain | Size |
|---|---|
| avr-gcc 7.3.0 | about 38 MB |
| arm-none-eabi-gcc 7-2017q4 | about 100 MB |
| xtensa (esp-x32) | about 334 MB |
| esp32 core 3.3.12, all tools | about 1.76 GB |
| arduino-pico | about 450 MB |

### Cited Findings
**Configuration and directories**, all from [arduino-cli 1.6 configuration](https://arduino.github.io/arduino-cli/1.6/configuration/):
- Config keys: `directories.data` (indexes plus platform installs), `directories.downloads` (default `{data}/staging`), `directories.user` (sketchbook; libraries go in `libraries/`), `board_manager.additional_urls`, `network.proxy`, `updater.enable_notification`, `library.enable_unsafe_install` (needed for `lib install --git-url/--zip-file`).
- Linux defaults: data is `~/.arduino15`, downloads is `~/.arduino15/staging`, and user is `~/Arduino`. The build cache is `$XDG_CACHE_HOME/arduino`, or `~/.config/arduino`.
- Env override pattern: `ARDUINO_` + key with underscores (e.g. `ARDUINO_DIRECTORIES_DATA`, `ARDUINO_DIRECTORIES_USER`). `ARDUINO_BOARD_MANAGER_ADDITIONAL_URLS` is space-separated. `ARDUINO_CONFIG_FILE` sets the config file.
- Precedence: flags, then env, then config file, then defaults. `arduino-cli config init` and `config dump --verbose` manage the config.
- The configuration page has no dedicated offline section. `network.cloud_api.skip_board_detection_calls: true` avoids Cloud API calls.

**Compile flags**, from [arduino-cli compile](https://arduino.github.io/arduino-cli/1.6/commands/arduino-cli_compile/):
- `--fqbn/-b`, `--output-dir`, `--build-path`, `--export-binaries/-e`, `--libraries` (repeatable), `--build-property` (repeatable), `--warnings none|default|more|all`, `--profile/-m`, `--clean`, `--only-compilation-database`, and the global `--json`.
- The docs do not enumerate the output-dir files. From my knowledge (not verified here), AVR builds produce `<sketch>.ino.elf`, `.ino.hex`, `.ino.with_bootloader.hex`, `.ino.eep` and `.ino.map`. ARM cores produce `.elf`, `.bin` and `.hex`. ESP32 produces `.elf`, `.bin`, `.bootloader.bin`, `.partitions.bin` and `.merged.bin`.

**Version pinning with `sketch.yaml` profiles**, from [sketch project file](https://arduino.github.io/arduino-cli/1.6/sketch-project-file/):
- Profiles pin `platform: arduino:avr (1.8.4)`. Third-party platforms also need `platform_index_url`. Libraries are pinned as `Servo (1.2.2)`, and `dir:` gives a local library path.
- Profile builds download missing items into an isolated cache inside the data dir and ignore globally installed cores. The first build therefore needs network access, or the cache must be pre-seeded.
- Run with `arduino-cli compile --profile <name>`; `default_profile` makes it the default.

**Latest versions and compressed linux-x86_64 download sizes** (computed from `size` fields in [Arduino package_index.json](https://downloads.arduino.cc/packages/package_index.json), the [Espressif index](https://espressif.github.io/arduino-esp32/package_esp32_index.json) and the [arduino-pico index](https://github.com/earlephilhower/arduino-pico/releases/download/global/package_rp2040_index.json), fetched 2026-11-27):

| Platform | Version | Core | Tools |
|---|---|---|---|
| `arduino:avr` | 1.8.8 | 7.2 MB | avr-gcc 7.3.0-atmel3.6.1-arduino7 = 38 MB, avrdude 8.0.0 = 1 MB, arduinoOTA = 3 MB |
| `arduino:megaavr` | 1.8.8 | 0.9 MB | avr-gcc = 39 MB |
| `arduino:samd` | 1.8.14 | 3.1 MB | arm-none-eabi-gcc 7-2017q4 = 100 MB, CMSIS 4.5.0 = 32 MB, CMSIS-Atmel = 2 MB, bossac, openocd; about 138 MB total |
| `arduino:mbed_nano` | 4.6.0 | 7.3 MB | arm-none-eabi-gcc 7-2017q4 = 100 MB, rp2040tools = 6 MB; about 108 MB total |
| `arduino:renesas_uno` | 1.6.0 | 14.1 MB | arm-none-eabi-gcc 7-2017q4 = 100 MB; about 105 MB total |
| `arduino:esp32` (Nano ESP32 only) | 2.0.13 | 86.6 MB | xtensa-esp32s3-elf-gcc esp-2021r2-patch5-8.4.0 = 68 MB; about 100 MB total |
| `esp32:esp32` | 3.3.12 | 51 MB | about 1.76 GB total (detail below) |
| `rp2040:rp2040` (arduino-pico) | 6.4.0 | 133.5 MB | pqt-gcc ARM = 118 MB, pqt-gcc-riscv = 192 MB; about 320 MB total |

- `esp32:esp32` 3.3.12 tool breakdown: esp-x32 (Xtensa gcc) = 334 MB, esp-rv32 = 591 MB, plus per-chip prebuilt libs of 46–101 MB each (esp32s3-libs = 92 MB) and esptool 84 MB.
- The Espressif index also lists an `esp32:esp32` 4.0.0 (tools about 2.1 GB, esp-rv32 822 MB). Its stability status was not checked.
- Extracted on-disk sizes are larger (roughly 3–5x for gcc). Download sizes come from the index; extracted sizes were not measured.

**FQBN board IDs** (from each core's `boards.txt`, fetched 2026-11-27):
- `arduino:avr` ([boards.txt](https://raw.githubusercontent.com/arduino/ArduinoCore-avr/master/boards.txt)): `uno`, `nano` (menu `cpu=atmega328|atmega328old|atmega168`), `mega` (menu `cpu=atmega2560|atmega1280`), `leonardo`, `micro`, `mini`, `diecimila`, `yun`, `unomini`, `ethernet`, `esplora`. Examples: `arduino:avr:nano:cpu=atmega328old`, `arduino:avr:mega:cpu=atmega2560`.
- `arduino:megaavr` ([boards.txt](https://raw.githubusercontent.com/arduino/ArduinoCore-megaavr/master/boards.txt)): `nona4809` (Nano Every), `uno2018` (Uno WiFi Rev2).
- `arduino:samd` ([boards.txt](https://raw.githubusercontent.com/arduino/ArduinoCore-samd/master/boards.txt)): `arduino_zero_edbg`, `arduino_zero_native`, `mkrzero`, `mkrwifi1010`, `mkr1000`, `nano_33_iot`, `mzero_bl`, `adafruit_circuitplayground_m0`, and others.
- `arduino:mbed_*` ([boards.txt](https://raw.githubusercontent.com/arduino/ArduinoCore-mbed/main/boards.txt)): `arduino:mbed_nano:nano33ble`, `arduino:mbed_nano:nanorp2040connect`, `arduino:mbed_rp2040:pico`, `arduino:mbed_giga:giga`, `arduino:mbed_portenta:envie_m7`, `nicla_sense`, `opta`.
- `arduino:renesas_uno` ([boards.txt](https://raw.githubusercontent.com/arduino/ArduinoCore-renesas/main/boards.txt)): `minima`, `unor4wifi`, `nanor4`, and `portenta_c33`, which belongs to the `renesas_portenta` package per its index (not verified).
- `esp32:esp32` ([boards.txt](https://raw.githubusercontent.com/espressif/arduino-esp32/master/boards.txt)): `esp32`, `esp32s3`, `esp32c3`, `nano_nora` (Arduino Nano ESP32), `esp32s3usbotg`.
- `rp2040:rp2040`: boards include Raspberry Pi Pico, Pico W, Pico 2 and 2W. The FQBN `rp2040:rp2040:rpipico` is from my knowledge and was not verified in boards.txt.

### Inferences
Suggested air-gapped recipe, built from the cited config behaviour:
1. On an online machine, set `ARDUINO_DIRECTORIES_DATA` and `ARDUINO_DIRECTORIES_USER` to a dedicated folder. Run `arduino-cli core update-index`, then `core install arduino:avr@1.8.8 arduino:samd@1.8.14 arduino:mbed_nano@4.6.0 arduino:renesas_uno@1.6.0`. Add `--additional-urls` for `esp32:esp32@3.3.12` and `rp2040:rp2040@6.4.0`. Then `lib install Servo ...`.
2. Copy the folder to the offline machine, or keep it on the external drive given the root-disk constraints.
3. Compile with `arduino-cli compile --fqbn arduino:avr:uno --output-dir out/uno/Blink <sketch>`.

Additional notes:
- Commit a `sketch.yaml` with pinned versions for reproducibility.
- Install ESP32 for only the needed chip if possible. It is by far the largest core, roughly 2 GB of downloads with esp-rv32 included.
- arm-none-eabi-gcc 7-2017q4 is shared by samd, mbed_nano and renesas_uno, so it is downloaded once.

### Gaps
- The arduino-cli docs have no official "offline mode" page. The pre-seeded-cache approach is inferred, not documented.
- Extracted disk footprints were not measured.
- Exact output-dir artifact names per core were not confirmed from the docs.

## Q4: Which official examples make good regression tests, what they print, and licensing for redistributing compiled artifacts

### Takeaway
The built-in examples (`arduino/arduino-examples`) are CC0 or public domain, so the sketch sources are free to redistribute. Compiled binaries, however, statically link the core and libraries. Most of these are LGPL-2.1+: AVR, SAMD, mbed, the ESP32 core, arduino-pico, ArduinoCore-API and the Servo library. ArduinoCore-renesas is MIT.
Redistributing ELF/HEX test artifacts is fine if LGPL obligations are honoured: provide or point to the exact core source version and allow relinking (ship the `.o` files or the sketch source plus the pinned build recipe).
Good deterministic tests are Blink (GPIO toggle every 1 s), ASCIITable (fixed, finite Serial output), AnalogReadSerial and DigitalReadSerial (value per line, controlled by the emulated pin or ADC), Fade (PWM duty), Servo Sweep (pulse width 0–180°), Wire `i2c_scanner`, master_reader/writer, and EEPROM examples.

### Cited Findings
**Licenses**
- `arduino/arduino-examples` is CC0-1.0. Each example header says "This example code is in the public domain." — GitHub API for [arduino-examples](https://github.com/arduino/arduino-examples); [AnalogReadSerial.ino](https://raw.githubusercontent.com/arduino/arduino-examples/main/examples/01.Basics/AnalogReadSerial/AnalogReadSerial.ino)
- Core licenses from the GitHub API: ArduinoCore-samd LGPL-2.1, arduino-esp32 LGPL-2.1, arduino-pico LGPL-2.1, ArduinoCore-API LGPL-2.1, Servo LGPL-2.1, ArduinoCore-renesas MIT (its LICENSE file is "MIT License, Copyright (c) 2022-2023 Arduino SA"), arduino-cli GPL-3.0. — [GitHub API](https://api.github.com/repos/arduino/ArduinoCore-renesas); [renesas LICENSE](https://raw.githubusercontent.com/arduino/ArduinoCore-renesas/main/LICENSE)
- ArduinoCore-avr and ArduinoCore-mbed have no top-level LICENSE file, but source headers are LGPL 2.1 or later. For example, `cores/arduino/wiring.c` (avr) and `cores/arduino/main.cpp` (mbed) say "GNU Lesser General Public License ... version 2.1 ... or (at your option) any later version". — [wiring.c](https://raw.githubusercontent.com/arduino/ArduinoCore-avr/master/cores/arduino/wiring.c); [mbed main.cpp](https://raw.githubusercontent.com/arduino/ArduinoCore-mbed/main/cores/arduino/main.cpp)
- Simulator licenses: avr8js and rp2040js MIT, simavr GPL-3.0, PICSimLab GPL-2.0. — GitHub API

**Example behaviour**
- AnalogReadSerial: `Serial.begin(9600)`, then a loop of `Serial.println(analogRead(A0)); delay(1);`. Output is one integer (0–1023 on 10-bit boards) per line, roughly every 1 ms plus print time. — [AnalogReadSerial.ino](https://raw.githubusercontent.com/arduino/arduino-examples/main/examples/01.Basics/AnalogReadSerial/AnalogReadSerial.ino)
- DigitalReadSerial: `Serial.begin(9600)`, then `Serial.println(digitalRead(2)); delay(1);`. Prints `0` or `1` per line. — [DigitalReadSerial.ino](https://raw.githubusercontent.com/arduino/arduino-examples/main/examples/01.Basics/DigitalReadSerial/DigitalReadSerial.ino)
- ASCIITable: `Serial.begin(9600); while(!Serial);`, then prints the header `ASCII Table ~ Character Map` and one line per byte 33..126 in the form `<char>, dec: N, hex: .., oct: .., bin: ..`. After that it loops forever with no output. — [ASCIITable.ino](https://raw.githubusercontent.com/arduino/arduino-examples/main/examples/04.Communication/ASCIITable/ASCIITable.ino)
- Blink: toggles `LED_BUILTIN` with `delay(1000)` and produces no Serial output. — [Blink.ino](https://raw.githubusercontent.com/arduino/arduino-examples/main/examples/01.Basics/Blink/Blink.ino)
- Library examples bundled in ArduinoCore-avr:
  - Wire: `SFRRanger_reader`, `digital_potentiometer`, `i2c_scanner`, `master_reader`, `master_writer`, `slave_receiver`, `slave_sender`.
  - EEPROM: `eeprom_clear`, `eeprom_crc`, `eeprom_get`, `eeprom_iteration`, `eeprom_put`, `eeprom_read`, `eeprom_update`, `eeprom_write`.
  - Source: [GitHub API ArduinoCore-avr libraries](https://api.github.com/repos/arduino/ArduinoCore-avr/contents/libraries/Wire/examples)
- Servo Sweep (public domain): `myservo.write(pos)` from 0 to 180 and back with `delay(15)`, giving about 2.7 s per half sweep. — [Sweep.ino](https://raw.githubusercontent.com/arduino-libraries/Servo/master/examples/Sweep/Sweep.ino)

### Inferences
**Suggested regression tiers**
1. **Core and boot**
   - Blink: assert the LED toggles at 1.0 s ± tolerance in virtual time.
   - ASCIITable: exact golden text compare. Deterministic and finite, so it is the best single UART test. `while(!Serial)` passes immediately on hardware-UART boards but blocks on native-USB boards unless USB CDC is emulated.
2. **GPIO, ADC and PWM**
   - DigitalReadSerial: drive pin 2 from Robot and expect `0` then `1`.
   - AnalogReadSerial: set the ADC channel A0 value (e.g. 512) and expect `512`, with the exact value depending on the ADC reference model.
   - Fade (`01.Basics/Fade`): assert PWM duty on pin 9 ramps in steps of 5 every 30 ms. This uses the Timer1 OC1A PWM model on the Uno.
   - Button (`02.Digital/Button`) and StateChangeDetection.
3. **Buses**
   - Wire `i2c_scanner`: attach known sensor models (e.g. BME280 at 0x76, LSM9DS1) and assert the printed address list.
   - `master_writer`/`slave_receiver` pair: multi-node, two Arduinos.
   - SPI: there are no SPI examples in ArduinoCore-avr. Use the `BarometricPressureSensor` and `DigitalPotControl` examples from arduino-examples `10.StarterKit`/SPI, if present (not verified).
4. **Timers and actuators**
   - Servo Sweep: measure the 50 Hz pulse width (544–2400 µs default range).
   - `tone()` (`02.Digital/toneMelody`).
   - `millis()` accuracy via BlinkWithoutDelay.
5. **Non-volatile storage**: EEPROM `eeprom_write` followed by `eeprom_read`, with persistence across reset.
6. **Library and sensor examples** (popular, mirroring Wokwi parts): LiquidCrystal_I2C HelloWorld, Adafruit SSD1306, DHT sensor library DHTtester, Adafruit BME280, OneWire/DallasTemperature, Adafruit NeoPixel strandtest.

**Licensing of compiled artifacts**
- Sketch source can be redistributed (CC0/public domain).
- Binaries embed LGPL core code. In practice this means:
  - Keep a notice of the cores and libraries used, with exact versions and source URLs.
  - Provide the pinned `sketch.yaml` and build script so users can rebuild and relink. This is the standard reading of LGPL §6 for static linking.
  - Do not strip copyright notices.
- RA4M1 (renesas_uno) artifacts carry MIT obligations only, but the bundled FSP and CMSIS licenses should be checked.
- For ESP32 artifacts, the prebuilt ESP-IDF libs are mostly Apache-2.0 with some blobs, and Wi-Fi/BT libraries are proprietary but redistributable binaries. Check before shipping.
- An alternative that avoids redistribution questions is to have CI build the artifacts from pinned sources and not commit binaries.

### Gaps
- Exact Serial output of Fade/SPI/Wire examples under each core was not captured (requires running).
- The license terms of the precompiled ESP-IDF blobs bundled in the esp32 `*-libs` packages were not reviewed.
- Whether arduino-examples contains SPI examples in 2026 was not re-checked.
- The legal interpretation of LGPL for test artifacts is my inference, not legal advice.
