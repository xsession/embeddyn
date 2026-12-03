# Top 20 Arduino (and Arduino-compatible) boards, 2025-2026: MCUs, on-board devices, cores, upload paths

Research date: 2026-11-27. Pin-mapping facts were checked against the current core repositories on GitHub (variant `pins_arduino.h` / `variant.cpp` / `variant.h` / `boards.txt`), downloaded this session. Spec facts not re-fetched this session are cited to the official docs page and listed in Gaps.

Core repo files used (base URLs):
- AVR: https://github.com/arduino/ArduinoCore-avr/blob/master/variants/
- megaAVR: https://github.com/arduino/ArduinoCore-megaavr/blob/master/variants/
- SAMD: https://github.com/arduino/ArduinoCore-samd/blob/master/variants/
- SAM: https://github.com/arduino/ArduinoCore-sam/blob/master/variants/arduino_due_x/
- Renesas: https://github.com/arduino/ArduinoCore-renesas/blob/main/variants/ and boards.txt
- mbed: https://github.com/arduino/ArduinoCore-mbed/blob/main/variants/ and boards.txt
- Zephyr: https://github.com/arduino/ArduinoCore-zephyr/blob/main/boards.txt
- ESP32: https://github.com/espressif/arduino-esp32/tree/master/variants
- ESP8266: https://github.com/esp8266/Arduino/blob/master/variants/nodemcu/pins_arduino.h

## Which boards rank top 20 by sales/usage/community?

### Takeaway
No public per-board unit sales or arduino-cli download counts exist. The ranking below combines the Arduino Store "Most Popular" list, the JetBrains State of Embedded 2025 survey (ESP32 38%, ATmega328 30% of embedded developers), and long-standing ecosystem prevalence. ATmega328P boards (Uno R3, Nano, Pro Mini, plus clones) and ESP32 DevKits lead. The Uno R4 pair, Nano ESP32 and the new UNO Q (Oct 2025) lead among currently sold official boards.

### Cited Findings
- Arduino Store "Most Popular" collection (Nov 2026), in display order: UNO Q 2GB (4.6/5, 92 reviews), Plug and Make Kit, Nano ESP32 with headers (47 reviews), UNO R4 WiFi (4.9/5, 189 reviews, the most reviewed), UNO R4 Minima (60), Nano Every (29), Student Kit, Nano Every with headers (20), MKR WiFi 1010, Mega 2560 Rev3 (41), Uno Rev3 (84), Nano (31). — [Arduino Store Most Popular](https://store.arduino.cc/collections/most-popular)
- JetBrains State of Embedded 2025 survey: "ESP32 (38%) and ATmega328 (30%) remain the most widely used microcontrollers". ATmega328 rose from 28% in 2024. STM32F103 is at 17% and RP2040 at 12%. Arduino kits are used by 37% of respondents for main projects and ESP32-based series by 42%. Enthusiasts favour ESP32 (43%) and ATmega328 (35%). — [JetBrains State of Embedded 2025](https://lp.jetbrains.com/the-state-of-embedded-2025)
- PopSci calls the UNO, MEGA2560 and NANO the most common Arduino boards. — [PopSci best Arduino starter kits 2025](https://www.popsci.com/?p=137277)
- Digitec/Galaxus best-seller lists for the Arduino brand feature the UNO R4 WiFi and Nano ESP32. — [Digitec Arduino toplist](https://www.digitec.ch/en/s1/producttype/toplist/brand/development-boards-kits-2621/arduino-15693); [Galaxus Arduino toplist](https://www.galaxus.de/en/s1/producttype/toplist/brand/development-boards-kits-2621/arduino-15693)
- UNO Q was announced on 7 Oct 2025, together with Qualcomm's acquisition of Arduino. It ships in 2 GB/16 GB ($44) and 4 GB/32 GB ($59) versions. — [Arduino blog](https://blog.arduino.cc/2025/10/07/a-new-chapter-for-arduino-with-qualcomm-uno-q-and-you/); [CNX Software](https://www.cnx-software.com/2025/10/07/qualcomm-acquires-arduino-introduces-arduino-uno-q-dual-brain-sbc/)
- Nano R4 (RA4M1) was launched 24 July 2025: ABX00142 without headers at $12.10, ABX00143 with headers at $13.30. — [Arduino blog](https://blog.arduino.cc/2025/07/24/introducing-the-arduino-nano-r4-small-in-size-big-on-possibilities/); [CNX Software](https://www.cnx-software.com/2025/07/25/arduino-nano-r4-board-launched-for-12-10-with-renesas-ra4m1-microcontroller/)
- The ArduinoCore-zephyr boards.txt now lists the UNO Q, Giga R1, Nano 33 BLE, Nano RP2040 Connect, Portenta H7/C33, Nicla, Opta, Nano Matter and a new "Arduino Ventuno Q" (variant `arduino_ventuno_q_stm32h5f5xx`). — [ArduinoCore-zephyr boards.txt](https://github.com/arduino/ArduinoCore-zephyr/blob/main/boards.txt)

### Ranked list (inferred ranking; see Inferences for method)

| # | Board | MCU (exact part) | Arch | Clock | Flash / RAM | USB approach | Arduino core (FQBN) | Upload mechanism |
|---|---|---|---|---|---|---|---|---|
| 1 | Arduino Uno R3 (+ CH340 clones) | ATmega328P-PU (DIP28); clones often ATmega328P-AU | AVR8 | 16 MHz crystal | 32 KB (0.5 KB Optiboot) / 2 KB, 1 KB EEPROM | ATmega16U2 USB-serial bridge (clones: CH340G) | `arduino:avr:uno` | Optiboot, STK500v1 at 115200 (`avrdude -c arduino`), DTR auto-reset |
| 2 | Arduino Nano (classic, + clones) | ATmega328P-AU (TQFP32, adds A6/A7 analog-only) | AVR8 | 16 MHz | 32 KB / 2 KB, 1 KB EEPROM | FT232RL on the original; CH340G on most clones | `arduino:avr:nano:cpu=atmega328` (Optiboot 115200) or `cpu=atmega328old` (ATmegaBOOT 57600, most clones) | STK500v1 serial bootloader, DTR auto-reset |
| 3 | ESP32 DevKitC / DOIT DevKit V1 (clone class) | ESP32-D0WD(-V3) in an ESP32-WROOM-32/32E module | Xtensa LX6 dual-core | 240 MHz | 4 MB ext. SPI flash / 520 KB SRAM | CP2102(N) on DevKitC; CH340C/CH9102F on clones | `esp32:esp32:esp32` (PlatformIO `esp32dev`) | ROM serial bootloader via esptool; DTR/RTS drive EN and GPIO0 |
| 4 | Arduino Mega 2560 Rev3 (+ clones) | ATmega2560-16AU | AVR8 | 16 MHz | 256 KB (8 KB bootloader) / 8 KB, 4 KB EEPROM | ATmega16U2 (clones: CH340G) | `arduino:avr:mega:cpu=atmega2560` | STK500v2 bootloader at 115200 (`avrdude -c wiring`) |
| 5 | NodeMCU ESP8266 v2 (Amica) / v3 (LoLin) | ESP8266EX in an ESP-12E/F module | Xtensa L106 (Tensilica) | 80/160 MHz | 4 MB ext. flash / ~80 KB user DRAM | CP2102 (v2) / CH340G (v3) | `esp8266:esp8266:nodemcuv2` | ROM serial bootloader via esptool; DTR/RTS auto-reset |
| 6 | Arduino UNO R4 WiFi | Renesas R7FA4M1AB3CFM (RA4M1) | Arm Cortex-M4F | 48 MHz | 256 KB + 8 KB data flash / 32 KB | ESP32-S3-MINI-1 bridges USB to the RA4M1 UART and also provides Wi-Fi/BLE | `arduino:renesas_uno:unor4wifi` | `bossac` (boards.txt `upload.tool.default=bossac`) through the ESP32-S3 bridge |
| 7 | Arduino UNO R4 Minima | R7FA4M1AB3CFM | Cortex-M4F | 48 MHz | 256 KB / 32 KB | Native USB on the RA4M1 | `arduino:renesas_uno:minima` | DFU bootloader with `dfu-util` (1200-baud touch) |
| 8 | Arduino Nano ESP32 | u-blox NORA-W106-10B (ESP32-S3) | Xtensa LX7 dual-core | 240 MHz | 16 MB ext. flash, 8 MB PSRAM / 512 KB SRAM | Native USB on the ESP32-S3 | `arduino:esp32:nano_nora` or `esp32:esp32:nano_nora` | DFU (Arduino default) or esptool |
| 9 | Arduino Pro Mini (mostly clones) | ATmega328P-AU | AVR8 | 16 MHz at 5 V / 8 MHz at 3.3 V | 32 KB / 2 KB | None on board; external FTDI/CH340 adapter on a 6-pin header (DTR reset) | `arduino:avr:pro:cpu=16MHzatmega328` / `8MHzatmega328` | ATmegaBOOT at 57600 |
| 10 | Arduino Leonardo | ATmega32U4 | AVR8 | 16 MHz | 32 KB (4 KB Caterina) / 2.5 KB, 1 KB EEPROM | Native USB (CDC/HID) | `arduino:avr:leonardo` | 1200-baud touch, then Caterina bootloader (AVR109, `avrdude -c avr109`) |
| 11 | SparkFun Pro Micro (and clones) / Arduino Micro | ATmega32U4 | AVR8 | 16 MHz at 5 V / 8 MHz at 3.3 V | 32 KB / 2.5 KB | Native USB | `arduino:avr:micro` / `arduino:avr:leonardo`, or `SparkFun:avr:promicro` | Caterina, same as Leonardo |
| 12 | Arduino Nano Every | ATmega4809 | megaAVR-0 (AVRxt) | 16 MHz from the 20 MHz internal oscillator (fuse-selected) | 48 KB / 6 KB, 256 B EEPROM | ATSAMD11D14A runs USB-serial plus a UPDI programmer ("muxto" firmware) | `arduino:megaavr:nona4809` | No bootloader; UPDI programming (avrdude `jtag2updi`) through the SAMD11, triggered by a 1200-baud touch |
| 13 | Arduino UNO Q (new, Oct 2025) | STM32U585 (MCU) + Qualcomm Dragonwing QRB2210 (Linux MPU) | Cortex-M33 + 4x Cortex-A53 | 160 MHz / 2.0 GHz | MCU: 2 MB / 786 KB | USB-C goes to the QRB2210; the MCU sits behind the Linux side | `arduino:zephyr:unoq` (ArduinoCore-zephyr) | Sketches run on Zephyr; flashed from App Lab / IDE via the Linux side (see Gaps) |
| 14 | Arduino Nano 33 BLE Sense Rev2 (and Nano 33 BLE) | nRF52840 in a u-blox NINA-B306 module | Cortex-M4F | 64 MHz | 1 MB / 256 KB | Native USB | `arduino:mbed_nano:nano33ble` | bossac-compatible Arduino bootloader, 1200-baud touch |
| 15 | Arduino Nano 33 IoT | ATSAMD21G18A | Cortex-M0+ | 48 MHz | 256 KB / 32 KB | Native USB | `arduino:samd:nano_33_iot` | SAM-BA bootloader + bossac, 1200-baud touch |
| 16 | Arduino Nano RP2040 Connect | Raspberry Pi RP2040 | Dual Cortex-M0+ | 133 MHz | 16 MB ext. QSPI flash / 264 KB | Native USB | `arduino:mbed_nano:nanorp2040connect` (also `rp2040:rp2040` Philhower) | ROM BOOTSEL / UF2 via picotool, 1200-baud touch |
| 17 | Arduino MKR WiFi 1010 | ATSAMD21G18A | Cortex-M0+ | 48 MHz | 256 KB / 32 KB | Native USB | `arduino:samd:mkrwifi1010` | SAM-BA + bossac |
| 18 | ESP32-S3-DevKitC-1 (and clones) | ESP32-S3 in an ESP32-S3-WROOM-1 (e.g. N8R8, N16R8) | Xtensa LX7 dual-core | 240 MHz | 8-16 MB / 512 KB (+ PSRAM) | Two USB-C ports: UART via a CP2102N bridge, plus native USB-Serial/JTAG | `esp32:esp32:esp32s3` | ROM bootloader via esptool (UART or native USB) |
| 19 | Arduino Due | AT91SAM3X8E (ATSAM3X8EA-AU) | Cortex-M3 | 84 MHz | 512 KB / 96 KB (64+32) | ATmega16U2 "programming port" plus native USB port | `arduino:sam:arduino_due_x_dbg` / `arduino_due_x` | 16U2 triggers erase+reset into the ROM SAM-BA; bossac |
| 20 | Arduino GIGA R1 WiFi | STM32H747XIH6 | Cortex-M7 + Cortex-M4 | 480 MHz + 240 MHz | 2 MB / 1 MB, + 16 MB QSPI flash, 8 MB SDRAM | Native USB (plus a USB-A host port) | `arduino:mbed_giga:giga` (also `arduino:zephyr`) | DFU bootloader with dfu-util |

Sources for the table rows (specs): [Uno R3](https://docs.arduino.cc/hardware/uno-rev3/), [Nano](https://docs.arduino.cc/hardware/nano/), [ESP32-DevKitC](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32/esp32-devkitc/user_guide.html), [Mega 2560](https://docs.arduino.cc/hardware/mega-2560/), [ESP8266 Arduino core](https://github.com/esp8266/Arduino), [UNO R4 WiFi](https://docs.arduino.cc/hardware/uno-r4-wifi/), [UNO R4 Minima](https://docs.arduino.cc/hardware/uno-r4-minima/), [Nano ESP32](https://docs.arduino.cc/hardware/nano-esp32/), [Pro Mini](https://docs.arduino.cc/retired/boards/arduino-pro-mini/), [Leonardo](https://docs.arduino.cc/hardware/leonardo/), [Micro](https://docs.arduino.cc/hardware/micro/), [Nano Every](https://docs.arduino.cc/hardware/nano-every/), [UNO Q](https://docs.arduino.cc/hardware/uno-q/), [Nano 33 BLE Sense Rev2](https://docs.arduino.cc/hardware/nano-33-ble-sense-rev2/), [Nano 33 IoT](https://docs.arduino.cc/hardware/nano-33-iot/), [Nano RP2040 Connect](https://docs.arduino.cc/hardware/nano-rp2040-connect/), [MKR WiFi 1010](https://docs.arduino.cc/hardware/mkr-wifi-1010/), [ESP32-S3-DevKitC-1](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32s3/esp32-s3-devkitc-1/user_guide.html), [Due](https://docs.arduino.cc/hardware/due/), [GIGA R1 WiFi](https://docs.arduino.cc/hardware/giga-r1-wifi/). Upload tools for the Renesas boards are confirmed from [renesas boards.txt](https://github.com/arduino/ArduinoCore-renesas/blob/main/boards.txt): minima/nanor4 use dfu-util and unor4wifi uses bossac.

Honorable mentions and status:
- **Arduino Nano R4**: RA4M1 Cortex-M4 48 MHz, 256 KB flash / 32 KB SRAM / 8 KB EEPROM, USB-C, Qwiic, launched July 2025. FQBN `arduino:renesas_uno:nanor4`, uploaded with dfu-util. In its variant, LED_BUILTIN = pin 22 and LEDR/G/B = 23/24/25 (not D13), and Wire1 is on pins 27/26. — [CNX Software](https://www.cnx-software.com/2025/07/25/arduino-nano-r4-board-launched-for-12-10-with-renesas-ra4m1-microcontroller/); [NANOR4 pins_arduino.h](https://github.com/arduino/ArduinoCore-renesas/blob/main/variants/NANOR4/pins_arduino.h)
- **Arduino Uno WiFi Rev2**: ATmega4809 + NINA-W102 + LSM6DS3TR IMU + ATECC608A. FQBN `arduino:megaavr:uno2018`. LED_BUILTIN = D25 = PD6 (not D13; D13 = PE2), Serial1 D0 = PC5 RX, D1 = PC4 TX. — [uno2018 pins_arduino.h](https://github.com/arduino/ArduinoCore-megaavr/blob/master/variants/uno2018/pins_arduino.h)
- **Arduino Zero**: ATSAMD21G18A with an EDBG debugger as the USB bridge (`arduino:samd:arduino_zero_edbg`). — [Zero docs](https://docs.arduino.cc/hardware/zero/)
- **Raspberry Pi Pico**: RP2040, used from Arduino via `rp2040:rp2040` or `arduino:mbed_rp2040:pico`; very popular, but not an Arduino-branded board.
- **Discontinued/retired**: Arduino Yún (ATmega32U4 + AR9331 Linux), Arduino 101 (Intel Curie), Arduino Pro Mini (official SKU retired; clones ubiquitous). — [Arduino retired boards](https://docs.arduino.cc/retired/)

### Inferences
- The ranking method weights things in this order: (a) the JetBrains MCU share (ATmega328 and ESP32 dominate, so classic 328P boards and ESP32 DevKits come first), (b) Arduino Store bestseller order (UNO Q, Nano ESP32, R4 WiFi/Minima, Nano Every, MKR WiFi 1010, Mega, Uno R3, Nano), (c) clone volume on marketplaces and the tutorial ecosystem (Pro Mini, NodeMCU, Pro Micro, ESP32-S3 DevKit). Positions 9-20 are ordinal judgements, not measured values.
- For emulation, the UNO Q is a top seller but needs a Cortex-M33 + Zephyr model plus a Linux bridge. In practice its sketch-side behaviour depends on the Arduino Zephyr "llext" loader, not on a bare-metal core.

### Gaps
- No public arduino-cli/Boards Manager core download stats or PlatformIO per-board usage counts were found. PlatformIO publishes no board-popularity ranking. — [PlatformIO boards docs](https://docs.platformio.org/en/latest/boards/)
- Element14's "Top 10 dev boards 2025" page timed out and was not read.
- UNO Q: the docs page fetched did not mention on-board LEDs or the exact STM32U585 ordering code. I believe it has an 8x13 LED matrix and RGB LEDs, and that the MCU is flashed from the QRB2210 over SWD, but this was not verified. The FQBN `arduino:zephyr:unoq` is inferred from boards.txt (`unoq.name=Arduino UNO Q`).
- These spec details come from docs pages and training knowledge and were not re-fetched this session; treat them as needing verification: clock/flash/RAM values in the table, Nano ESP32 flash/PSRAM sizes, Due RAM split, and the MKR WiFi 1010 crypto chip (ATECC508A vs 608A).
- The current sale status of the Due and Uno WiFi Rev2 was not verified.

## For each board: LED_BUILTIN and Serial pin-to-port mapping, on-board chips, buses and I2C addresses

### Takeaway
Seven boards still use D13 for LED_BUILTIN but on different ports: PB5 (328P), PB7 (2560), PC7 (32U4), PE2 (4809), P111/P102 (RA4M1 Minima/WiFi), PA17 (SAMD21), PB27 (SAM3X). Exceptions: MKR (D6 = PA20), Uno WiFi Rev2 (D25 = PD6), Giga (green RGB LED PJ13), Nano R4 (pin 22), and ESP boards (GPIO2 / RGB GPIO48 / none). Several Arduino variants call USB CDC "Serial" and the D0/D1 UART "Serial1".

### Cited Findings (pin mapping, from core variant files)

| Board | LED_BUILTIN (Arduino pin -> MCU port) | Other LEDs | Serial on D0/D1 (RX / TX) | Main I2C (SDA / SCL) | Source |
|---|---|---|---|---|---|
| Uno R3 / Nano / Pro Mini (ATmega328P) | D13 -> PB5 | Uno: TX/RX LEDs driven by the 16U2, not by the 328P | `Serial` = USART0: D0 = PD0 RXD, D1 = PD1 TXD | A4 = PC4 / A5 = PC5 | [standard variant](https://github.com/arduino/ArduinoCore-avr/blob/master/variants/standard/pins_arduino.h) |
| Mega 2560 | D13 -> PB7 | — | `Serial` D0 = PE0 / D1 = PE1; Serial1 D19 = PD2 / D18 = PD3; Serial2 D17 = PH0 / D16 = PH1; Serial3 D15 = PJ0 / D14 = PJ1 | D20 = PD1 / D21 = PD0 | [mega variant](https://github.com/arduino/ArduinoCore-avr/blob/master/variants/mega/pins_arduino.h) |
| Leonardo / Micro / Pro Micro (ATmega32U4) | D13 -> PC7 (no LED on Pro Micro) | LED_BUILTIN_RX = D17 (PB0), LED_BUILTIN_TX = D30 (PD5) | `Serial` = USB CDC; `Serial1` D0 = PD2 RXD1 / D1 = PD3 TXD1 | D2 = PD1 / D3 = PD0 | [leonardo pins_arduino.h](https://github.com/arduino/ArduinoCore-avr/blob/master/variants/leonardo/pins_arduino.h) (LED_BUILTIN 13, RX 17, TX 30 confirmed) |
| Nano Every (ATmega4809) | D13 -> PE2 | — | `Serial` (USB via SAMD11) = USART3 on PB4 TX / PB5 RX; `Serial1` D0 = PC5 RX / D1 = PC4 TX (USART1 alt mux) | A4 / A5 (TWI0, PA2/PA3 per variant) | [nona4809 pins_arduino.h](https://github.com/arduino/ArduinoCore-megaavr/blob/master/variants/nona4809/pins_arduino.h) |
| UNO R4 Minima (RA4M1) | D13 -> P111 | — | `Serial` = USB CDC; `Serial1` D0 = P301 / D1 = P302 | D18/A4 = P101 / D19/A5 = P100 | [MINIMA variant.cpp](https://github.com/arduino/ArduinoCore-renesas/blob/main/variants/MINIMA/variant.cpp) |
| UNO R4 WiFi (RA4M1) | D13 -> P102 | 12x8 = 96-LED charlieplexed matrix on D28-D38 = P003, P004, P011, P012, P013, P015, P204, P205, P206, P212, P213 | `Serial` = USB via the ESP32-S3 bridge; `Serial1` D0 = P301 / D1 = P302 | Wire D18 = P101 / D19 = P100; Wire1 (Qwiic) on pins 27/26 | [UNOWIFIR4 variant.cpp](https://github.com/arduino/ArduinoCore-renesas/blob/main/variants/UNOWIFIR4/variant.cpp); [Arduino_LED_Matrix.h](https://github.com/arduino/ArduinoCore-renesas/blob/main/libraries/Arduino_LED_Matrix/src/Arduino_LED_Matrix.h) (NUM_LEDS 96, port masks) |
| Nano 33 IoT (SAMD21) | D13 -> PA17 | — | `Serial1` D0 = PB23 RX / D1 = PB22 TX (SERCOM5); SerialHCI to NINA on pins 22-25 with RTS/CTS | D18/A4 = PB08 / D19/A5 = PB09 (SERCOM4) | [nano_33_iot variant.h/.cpp](https://github.com/arduino/ArduinoCore-samd/tree/master/variants/nano_33_iot) |
| MKR WiFi 1010 (SAMD21) | **D6** -> PA20 | — | `Serial1` D13 = PB23 RX / D14 = PB22 TX (SERCOM5); Serial2 to NINA on 26/27 with RTS/CTS on 28/29 | D11 = PA08 / D12 = PA09 | [mkrwifi1010 variant](https://github.com/arduino/ArduinoCore-samd/tree/master/variants/mkrwifi1010) |
| Zero (SAMD21) | D13 -> PA17 | RXL = pin 25, TXL = pin 26 | `Serial` = EDBG UART on PB22/PB23 (SERCOM5); `Serial1` D0 = PA11 / D1 = PA10 (SERCOM0) | D20 / D21 = PA22 / PA23 | [arduino_zero variant](https://github.com/arduino/ArduinoCore-samd/tree/master/variants/arduino_zero) |
| Due (SAM3X8E) | D13 -> PB27 (TIOB0) | RXL = D72 (PC30), TXL = D73 (PA21) | `Serial` (programming port) D0 = PA8 URXD / D1 = PA9 UTXD | D20 / D21 = PB12 / PB13 (TWI1) | [arduino_due_x variant](https://github.com/arduino/ArduinoCore-sam/tree/master/variants/arduino_due_x) |
| Nano 33 BLE / BLE Sense (nRF52840) | D13 -> P0.13 | LEDR P0.24, LEDG P0.16, LEDB P0.06 (RGB, active low); LED_PWR P1.09 | `Serial1`: the variant defines PIN_SERIAL_TX = 0 (P1.03) and RX = 1 (P1.10). This is swapped relative to the usual D0 = RX convention. | Wire D18 = P0.31 / D19 = P0.02; internal sensor bus Wire1 = pins 30/31 | [ARDUINO_NANO33BLE pins_arduino.h + variant.cpp](https://github.com/arduino/ArduinoCore-mbed/tree/main/variants/ARDUINO_NANO33BLE) |
| Nano RP2040 Connect | D13 -> GPIO6 (also SPI SCK) | The RGB LED is wired to NINA-W102 GPIOs, not the RP2040 (LEDR/G/B commented out in the variant) | `Serial1` D0 = GPIO1 RX / D1 = GPIO0 TX | D18/A4 = GPIO12 / D19/A5 = GPIO13 | [NANO_RP2040_CONNECT variant](https://github.com/arduino/ArduinoCore-mbed/tree/main/variants/NANO_RP2040_CONNECT) |
| GIGA R1 WiFi (STM32H747) | pin 87 = LEDG -> PJ13 (D13 is PH6) | LEDR pin 86 = PI12, LEDB pin 88 = PE3 | `Serial1` D0 = PB7 RX / D1 = PA9 TX; Serial2 D19/D18, Serial3 D17/D16, Serial4 D15/D14 | D20/D21; Wire1 PH12 / PB6; Wire2 D9/D8 | [GIGA variant](https://github.com/arduino/ArduinoCore-mbed/tree/main/variants/GIGA) |
| Nano ESP32 (ESP32-S3) | D13 -> GPIO48 | LED_RED GPIO46, LED_GREEN GPIO0, LED_BLUE GPIO45 (RGB) | `Serial0` D0 = GPIO44 RX / D1 = GPIO43 TX | A4 = GPIO11 / A5 = GPIO12 | [arduino_nano_nora pins_arduino.h](https://github.com/espressif/arduino-esp32/blob/master/variants/arduino_nano_nora/pins_arduino.h). The file has two maps: Arduino pin numbering (D13 = 13) and GPIO numbering (D13 = 48). |
| ESP32 DevKit (generic `esp32` variant) | No LED_BUILTIN defined in the generic variant; DOIT DevKit V1 clones have a blue LED on GPIO2 | — | `Serial` (UART0) TX = GPIO1 / RX = GPIO3 | GPIO21 / GPIO22 | [esp32 pins_arduino.h](https://github.com/espressif/arduino-esp32/blob/master/variants/esp32/pins_arduino.h) |
| ESP32-S3 DevKitC (generic `esp32s3` variant) | LED_BUILTIN = RGB (WS2812) on GPIO48 (`PIN_RGB_LED 48`) | — | TX = GPIO43 / RX = GPIO44 | GPIO8 / GPIO9 | [esp32s3 pins_arduino.h](https://github.com/espressif/arduino-esp32/blob/master/variants/esp32s3/pins_arduino.h) |
| NodeMCU ESP8266 | LED_BUILTIN = GPIO2 (ESP-12 module LED, active low); LED_BUILTIN_AUX = GPIO16 (board LED) | — | TX = GPIO1 / RX = GPIO3 | D2 = GPIO4 / D1 = GPIO5 | [nodemcu pins_arduino.h](https://github.com/esp8266/Arduino/blob/master/variants/nodemcu/pins_arduino.h) |

### Cited Findings (on-board extra chips)
- **Nano 33 BLE Sense Rev2**: 9-axis IMU (library Arduino_BMI270_BMM150), MP34DT06JTR PDM microphone, APDS9960 proximity/gesture/colour sensor, LPS22HB barometer (260-1260 hPa), HS3003 temperature/humidity sensor (±0.2 °C). — [Nano 33 BLE Sense Rev2 docs](https://docs.arduino.cc/hardware/nano-33-ble-sense-rev2/)
- Nano 33 BLE Sense variant control pins: PIN_ENABLE_SENSORS_3V3 = 33 and PIN_ENABLE_I2C_PULLUP = 32 (sensor power and I2C pull-ups are GPIO-gated), PIN_INT_APDS = 26 (P0.19), PDM PWR = P0.17. — [ARDUINO_NANO33BLE pins_arduino.h / variant.cpp](https://github.com/arduino/ArduinoCore-mbed/tree/main/variants/ARDUINO_NANO33BLE)
- **Nano RP2040 Connect** has a NINA-W102 (ESP32) on SPI (NINA_RESETN = 24, NINA_GPIO0 = 20), an IMU interrupt pin, and PDM mic data/clock on RP2040 GPIO22/GPIO23. — [NANO_RP2040_CONNECT variant.cpp](https://github.com/arduino/ArduinoCore-mbed/blob/main/variants/NANO_RP2040_CONNECT/variant.cpp)
- **Nano 33 IoT** has a NINA-W102 on SPI1 plus an HCI UART (pins 22-25 with RTS/CTS) for BLE. — [nano_33_iot variant.h](https://github.com/arduino/ArduinoCore-samd/blob/master/variants/nano_33_iot/variant.h)
- **UNO R4 WiFi**: the ESP32-S3-MINI-1 provides the USB bridge and Wi-Fi/BLE, plus the 12x8 LED matrix and Qwiic connector (Wire1). It also has a CAN controller with TX = D10, RX = D13 (shared with the R4 Minima). — [UNOWIFIR4 pins_arduino.h](https://github.com/arduino/ArduinoCore-renesas/blob/main/variants/UNOWIFIR4/pins_arduino.h); [UNO R4 WiFi docs](https://docs.arduino.cc/hardware/uno-r4-wifi/)
- **GIGA R1 WiFi** has two CAN peripherals: CAN0 TX PB13 / RX PB5 and CAN1 TX PH13 / RX PB8. — [GIGA pins_arduino.h](https://github.com/arduino/ArduinoCore-mbed/blob/main/variants/GIGA/pins_arduino.h)
- **UNO Q**: WCBN3536A module (Wi-Fi 5 dual-band + BT 5.1), Qwiic connector, bottom high-speed connectors (MIPI-CSI/DSI, audio). — [UNO Q docs](https://docs.arduino.cc/hardware/uno-q/)

### Inferences (I2C addresses: standard datasheet/library default addresses, not stated on the docs pages fetched)
- Nano 33 BLE Sense Rev2 internal Wire1: BMI270 0x68, BMM150 0x10, LPS22HB 0x5C, HS3003 0x44, APDS9960 0x39. Rev1 (also sold until replaced): LSM9DS1 0x6B (accel/gyro) + 0x1E (mag), HTS221 0x5F, LPS22HB 0x5C, APDS9960 0x39, MP34DT05 mic.
- Nano 33 IoT: LSM6DS3 IMU at 0x6A, ATECC608A at 0x60, both on the main Wire bus.
- Nano RP2040 Connect: LSM6DSOX at 0x6A, ATECC608A at 0x60, on Wire (GPIO12/13).
- MKR WiFi 1010: ECC508A/608A crypto at 0x60 and BQ24195L PMIC/charger at 0x6B.
- Uno WiFi Rev2: ATECC608A at 0x60. The LSM6DS3TR IMU is on SPI on this board (unverified).
- GIGA R1 WiFi: ATECC608A at 0x60; Murata 1DX (CYW4343W) Wi-Fi/BT over SDIO/UART.
- Nano 33 BLE Sense: the Rev1/Rev2 sensor sets differ, so an emulator must pick a revision. Firmware usually probes WHO_AM_I registers (BMI270 chip-id 0x24; LSM9DS1 WHO_AM_I 0x68).

### Gaps
- Exact I2C addresses were not confirmed from a fetched schematic or library source this session. The values above are the standard part defaults (address-select pin states not checked).
- The Nano Every I2C port pins (PA2/PA3) were not re-checked in the fetched file.
- No mapping was gathered for UNO Q pins (the Zephyr devicetree overlay was not read).

## Boards sharing an MCU (grouping)

### Takeaway
14 MCU families cover all 20 boards plus the honorable mentions. Building one emulated MCU model in each of the ATmega328P, ESP32, ESP32-S3, SAMD21G18, RA4M1 and ATmega32U4 groups covers 13 of the top 20 boards. Only the board-level wiring (LED pin, USB bridge, extra chips) differs within a group.

### Cited Findings
- Groupings follow the MCU parts in the table above (sources per row). Core packages are confirmed by the boards.txt files of [ArduinoCore-renesas](https://github.com/arduino/ArduinoCore-renesas/blob/main/boards.txt), [ArduinoCore-mbed](https://github.com/arduino/ArduinoCore-mbed/blob/main/boards.txt) (nano33ble, nanorp2040connect, giga, pico, portenta, nicla, opta) and [ArduinoCore-zephyr](https://github.com/arduino/ArduinoCore-zephyr/blob/main/boards.txt).

| MCU group | Boards (rank) | Core(s) | Board-level differences |
|---|---|---|---|
| ATmega328P | Uno R3 (1), Nano (2), Pro Mini (9) | arduino:avr | USB bridge 16U2 / FT232RL / CH340 / none; bootloader Optiboot 115200 vs ATmegaBOOT 57600; 8 vs 16 MHz; Nano adds A6/A7 |
| ATmega32U4 | Leonardo (10), Micro / Pro Micro (11), (Yún, retired) | arduino:avr | Native USB; Pro Micro has no D13 LED |
| ATmega2560 | Mega 2560 (4) | arduino:avr | 4 UARTs; stk500v2 |
| ATmega4809 | Nano Every (12), Uno WiFi Rev2 (HM) | arduino:megaavr | UPDI via SAMD11 (Every) or 32U2 (WiFi Rev2); LED PE2 vs PD6 |
| SAMD21G18A | Nano 33 IoT (15), MKR WiFi 1010 (17), Zero (HM) | arduino:samd | Native USB SAM-BA; Zero uses EDBG; MKR LED on D6/PA20 |
| SAM3X8E | Due (19) | arduino:sam | 16U2 + native USB |
| RA4M1 (R7FA4M1AB3CFM) | UNO R4 WiFi (6), UNO R4 Minima (7), Nano R4 (HM) | arduino:renesas_uno | WiFi: ESP32-S3 bridge + bossac + LED matrix; Minima/Nano R4: native USB DFU |
| nRF52840 | Nano 33 BLE Sense Rev2 / Nano 33 BLE (14) | arduino:mbed_nano (also arduino:zephyr) | Sensors on Sense only |
| RP2040 | Nano RP2040 Connect (16), Raspberry Pi Pico (HM) | arduino:mbed_nano / arduino:mbed_rp2040 / rp2040:rp2040 | Connect adds NINA-W102, LSM6DSOX, ATECC608A, mic |
| ESP32-S3 | Nano ESP32 (8), ESP32-S3-DevKitC-1 (18), and the bridge chip on UNO R4 WiFi | esp32:esp32 / arduino:esp32 | Nano: NORA-W106 + DFU, RGB on 46/0/45; DevKitC: CP2102N + native USB, WS2812 on GPIO48 |
| STM32H747 | GIGA R1 WiFi (20), Portenta H7 (HM) | arduino:mbed_giga / arduino:mbed_portenta / arduino:zephyr | Dual-core M7+M4 |
| ESP32 classic (ESP32-D0WD) | ESP32 DevKitC/DOIT (3); also inside NINA-W102 on Nano 33 IoT, MKR 1010, Nano RP2040 Connect, Uno WiFi Rev2 | esp32:esp32 | Bridge CP2102 vs CH340; LED GPIO2 on DOIT only |
| ESP8266EX | NodeMCU v2/v3 (5) | esp8266:esp8266 | CP2102 vs CH340 |
| STM32U585 (+ QRB2210) | UNO Q (13) | arduino:zephyr | Linux-side MPU plus Zephyr MCU |

### Inferences
- The ESP32 classic part is the most widespread silicon across this list. It is the main MCU of the ESP32 DevKit and also the Wi-Fi/BLE co-processor (NINA-W102, running Arduino's nina-fw) on four official boards. An emulator could model NINA as an SPI/UART peripheral speaking the WiFiNINA protocol instead of emulating a second ESP32.
- Similarly, the ESP32-S3 on the UNO R4 WiFi can be modelled as a USB-serial bridge plus a "Serial2 AT/RPC" peripheral rather than a full second core.

### Gaps
- The Uno WiFi Rev2 USB bridge (ATmega32U2 running mEDBG) and its current availability were not verified this session.
- The UNO Q's MCU-to-MPU interconnect (RPC/bridge over UART/SPI) was not researched.
