# Popular parts: what embeddyn emulates and how it is checked

embeddyn keeps a ranked list of the 1000 microcontrollers, sensors, displays and actuators that embedded developers
and makers use most, with the state of each in embeddyn. The list itself is [The 1000 most popular parts](popular-parts.md);
this page says how it is made and what the work on it added.

## The list

`embeddyn/mechatronics/boardkit/popular_parts.json` holds 300 microcontrollers, 350 sensors, 150 displays and 200
actuators and driver chips, ranked by their presence on development boards and maker modules, in libraries
(Arduino, PlatformIO, ESPHome, Tasmota, TFT_eSPI, u8g2, Klipper, SimpleFOC) and in developer surveys. Each row keeps
its evidence and sources. The first few dozen of each category are ordered with care; further down, neighbours a few
dozen places apart are not meaningfully ordered.

```bash
python -m embeddyn.mechatronics.popular_parts refresh [RENODE_TREE]   # set every row's status from the trees
python -m embeddyn.mechatronics.popular_parts doc                     # write docs/reference/popular-parts.md
python -m embeddyn.mechatronics.popular_parts gaps 40 sensor          # the most popular parts not supported yet
```

| Status | Meaning |
|---|---|
| supported | a chip file of the part (microcontrollers), or a sensor model or driver, a board part kind, or a catalog part with an electrical model of that name; some through a generic model (a DHT22 through `DHT`) |
| relative | only a chip file of another member of the family: `embeddyn mechatronics target new PART --like RELATIVE` starts from it |
| unfinished | a chip file marked `// UNFINISHED` |
| in tree | Renode has a model of that name that embeddyn does not offer yet |
| missing | none of these |

The page of the list is generated: change the JSON or the trees and run `doc` again, never edit the page.

## How a part is added

Each part is written from its data sheet and protocol documents, and is done only when the library or firmware
people really use runs against it.

* **A module or display** gets a Renode model (`Peripherals/Parts` or `Peripherals/Sensors`), a wiring snippet, and
  lines for `tools/avr/examples/run_examples.py` (or the ESP32 runner) that build an Arduino sketch, run it on an
  emulated board and check its serial output and the model's state. In embeddyn it becomes a board part kind
  (`boardkit/kinds.py`) and a row of the [Arduino bench](lab.md#arduino-bench) with its 3-D shape.
* **A sensor chip** with a register interface gets a model and a CHSM driver checked against each other on the
  [sensor bench](sensor-chips.md): `embeddyn mechatronics sensor new | try | add`.
* **A microcontroller** gets a chip file: `embeddyn mechatronics target find | new | check`. `check --finish` takes
  the `// UNFINISHED` mark away only after a program has written through the chip's UART.

When the library people use is not installed, the part is proven with a sketch written from the data sheet's
protocol, and the library is named below under [Libraries not installed](#libraries-not-installed).

```bash
python tools/avr/examples/run_examples.py MAX6675 pn532 modules4      # in the Renode tree: Arduino lines by name
embeddyn mechatronics sensor try work/ina3221                          # a sensor's model and driver on the bench
python -m embeddyn.mechatronics.sensor_bench -q ina3221 lm75a          # the bench on chips that are in the trees
embeddyn mechatronics target check cpus/st/stm32h723zg                 # a chip file
python -m embeddyn.mechatronics.arduino_parts write                   # the catalog file after a change of the table
```

![Batch 3's QSPI display controllers in the Catalog workspace](../images/parts/catalog-qspi.png)

## Batch 1

| Part | What it is | In embeddyn | Proven with |
|---|---|---|---|
| MCP23017, MCP23008 | I2C GPIO expanders | `Parts.MCP23017`, kind `io_expander` | Adafruit MCP23017 library examples |
| PCF8574, PCF8574A | I2C quasi-bidirectional expanders | `Parts.PCF8574`, kind `io_expander` | Adafruit PCF8574 examples |
| MCP4725 | 12-bit I2C DAC | `Parts.MCP4725` (feeds any MCU's ADC), kind `dac` | Adafruit MCP4725, EEPROM sketch |
| DRV2605L, DRV2605 | haptic driver | `Parts.DRV2605`, kind `haptic` | Adafruit DRV2605 |
| APA102 (DotStar) | SPI addressable LEDs | `Parts.APA102`, kind `dotstar` | FastLED |
| SH1107 | OLED 128 x 128 / 128 x 64 | `Parts.SH1107`, kind `oled_sh1107` | Adafruit SH110X |
| SSD1331 | RGB OLED 96 x 64 | `Parts.SSD1331`, kind `oled_ssd1331` | Adafruit SSD1331 |
| RM67162 | AMOLED 240 x 536 on QSPI | `Parts.RM67162` | frame test; the ESP32 QSPI test of batch 3 |
| MAX98357A, INMP441 | I2S amplifier and microphone | `Parts.MAX98357A`, `Parts.INMP441`, kinds `i2s_amp`, `i2s_mic` | I2S sketch on a Nano 33 BLE |
| MAX6675 | thermocouple converter | `Sensors.MAX6675` and a CHSM driver | MAX6675 library, sensor bench |
| PN532 | NFC reader (I2C or SPI) | `Parts.PN532` | Adafruit PN532 |
| CST816S | capacitive touch | `Parts.CST816S` | CST816S library on an ESP32 |
| A3144, GUVA-S12SD, MAX4466, PAM8403 | Hall switch, UV sensor, microphone amplifier, class-D amplifier | `Parts.HallSwitch`, `UvSensorModule`, `ElectretAmplifier`, `ClassDAmplifier`; the `microphone` and `speaker` kinds | analog module sketch |
| DYNAMIXEL XL430-W250, Feetech STS3215 | smart servos on a half-duplex bus | `Parts.DynamixelXL430`, `Parts.FeetechSTS3215` on `HalfDuplexServoBus`, kind `smart_servo` | Dynamixel2Arduino; a protocol sketch for the STS3215 |
| ATGM336H, u-blox NEO-M9N, ZED-F9P | GNSS receivers (NMEA, UBX, RTK) | `Parts.ATGM336H`, `UbloxNeoM9N`, `UbloxZedF9P`, kind `gnss` | TinyGPSPlus, NMEA and UBX sketches |
| SIMCom SIM900, Quectel BG96 | mobile network modems (AT commands) | `Parts.SIM900`, `Parts.BG96`, kind `modem` | an Arduino sketch for each in `examples/mechatronics/projects/gsm-modems`; [guide](../lab/modems.md) |
| PMS5003, MH-Z19B, SDS011 | particle and CO2 sensors on UART | `Parts.PMS5003`, `MHZ19B`, `SDS011`, kind `uart_sensor` | PMS Library, MH-Z19, Nova Fitness SDS |
| TF-Luna, TFmini-S | lidar rangers (UART or I2C) | `Parts.TFLuna`, `Parts.TFminiS` | TFMPlus |

## Batch 2

| Part | What it is | In embeddyn | Proven with |
|---|---|---|---|
| ILI9225, RA8875 | TFT controllers | `Parts.ILI9225`, `Parts.RA8875`, kinds `tft_ili9225`, `tft_ra8875` | TFT_22_ILI9225, Adafruit RA8875 |
| ST7565, ST7567 | 128 x 64 LCDs (SPI, 8080 or I2C) | `Parts.ST7565`, `Parts.ST7567`, kinds `lcd_st7565`, `lcd_st7567` | U8g2 |
| SSD1963, ST7262 | 800 x 480 controllers (8080, RGB from the GIGA's LTDC) | `Parts.SSD1963`, `Parts.ST7262` | sketches of their own |
| TM1638 | LED and key board | `Parts.TM1638` with a segment display, kind `tm1638` | TM1638plus |
| IS31FL3731 | charlieplexed LED matrix | `Parts.IS31FL3731`, kind `led_matrix_is31fl3731` | Adafruit IS31FL3731 |
| TLC5947, TLC5940 | 24- and 16-channel PWM LED drivers | `Parts.TLC5947`, `Parts.TLC5940`, kinds `tlc5947`, `tlc5940` | Adafruit TLC5947, Tlc5940 |
| HT1621 | segment LCD driver | `Parts.HT1621`, kind `lcd_ht1621` | HT1621 library |
| BLDC motor, DRV8313, SimpleFOC Shield (L6234), DRV8302 | three-phase motor and its drivers | `Parts.BldcMotor`, `TripleHalfBridge`, `DRV8302`, kinds `bldc_driver`, `gate_driver` | Simple FOC, six-step sketches |
| 4-wire PWM fan | fan with tachometer | `Parts.PwmFan`, kind `pwm_fan` | PWM and tach sketch |
| LM386, PCM5102A | audio amplifier, I2S DAC | `Parts.LM386`, `Parts.PCM5102A`, kinds `audio_amp`, `i2s_dac` | tone sketches, measured at the speaker |
| MCP3008/3004, PAJ7620U2, AS3935 | SPI ADC, gesture sensor, lightning detector | `Sensors.MCP3008`, `PAJ7620`, `AS3935` and CHSM drivers | Adafruit MCP3008, RevEng PAJ7620, SparkFun AS3935 |
| XPT2046 | resistive touch | the tree's `Sensors.TSC2046` | XPT2046_Touchscreen |
| GP2Y0A21YK0F, FC-28 / YL-69 | IR ranger, soil probe | `Parts.GP2Y0A21YK0F`, `ResistiveSoilModule`, kinds `ir_ranger`, `soil_probe` | analog sketch |
| AS608, HLK-LD2410, JSN-SR04T | fingerprint reader, presence radar, waterproof ultrasonic | `Parts.AS608`, `LD2410`, `JSNSR04T` | Adafruit Fingerprint, MyLD2410, NewPing |
| OV2640, OV5640 | DVP cameras | `Sensors.OV2640`, `Sensors.OV5640` with the STM32H7 DCMI, kind `camera` | camera sketch on the GIGA |

## Batch 3

Batch 3 was being integrated while this page was written; parts marked *own sketch* wait for their library.

| Part | What it is | In embeddyn | Proven with |
|---|---|---|---|
| SK9822 | APA102-like LED strip | `Parts.SK9822`, kind `dotstar_sk9822` | FastLED |
| TM1640, TM1650, TM1621 / TM1621E | LED and segment LCD drivers | `Parts.TM1640`, `TM1650`, `TM1621`, kinds `tm1640`, `tm1650`, `lcd_tm1621` | own sketches; HT1621 library on the TM1621 |
| HUB75 (ICN2037, FM6126A) | RGB LED matrix panels | `Parts.Hub75Panel`, kind `hub75` | own sketch on a Mega |
| CST816D | capacitive touch | `Parts.CST816D` | CST816S library on an ESP32 |
| SH8601, CO5300, RM690B0, ST77916, NV3041A, AXS15231B, SPD2010 | QSPI AMOLED and LCD controllers | `Parts.QspiPanel` and one class each, kinds `qspi_*` | Arduino_GFX's init tables replayed on the classic ESP32's SPI3 |
| SSD1322, SSD1325, SSD1362, SH1122 | grey OLEDs | `Parts.SSD1322` ... on `SolomonGreyOled`, kind `oled_ssd1322` ... | U8g2 |
| UC1609, ST75256, ST7305, ST7302, KS0108 | monochrome LCDs | one class each | U8g2 (ST7302: own sketch) |
| Sharp LS013B7DH03 / LS027B7DH01, SSD1677, IT8951 | memory LCD, e-paper | `Parts.SharpMemoryLcd`, `SSD1677`, `IT8951` | U8g2 (Sharp); own sketches |
| PCA9555 / TCA9555 / XL9555 family, PCF8575, MCP23S17 / MCP23S08, AW9523, SX1509, CH422G, 74HC164 | I/O expanders and shift register | `Parts.PCA9555`, `PCF8574` (`chip: PCF8575`), `MCP23S17`, `AW9523`, `SX1509`, `CH422G`, `ShiftRegister164`, kind `io_expander` | Adafruit PCF8575 and MCP23xxx examples; own sketches |
| MCP4728 | quad DAC | `Parts.MCP4728` | own sketch |
| Hiwonder LX-16A, Waveshare ST3215, Pololu Maestro, RoboClaw, ODrive v3.6 | servo and motor controllers | `Parts.LX16A`, `FeetechSTS3215`, `PololuMaestro`, `RoboClaw`, `ODrive` | own protocol sketches |
| DRV8301, DRV8323(RS), DRV8316(R), TMC6300 | three-phase drivers | `Parts.DRV8301` ... on `ThreePhaseDriver`, `TMC6300`, kinds `spi_bldc_driver`, `tmc6300` | Simple FOC with SPI set-up of its own |
| Cytron MD10C, DRV8838, MAX14870 | brushed DC drivers | `Parts.BrushedDcDriver`, kind `brushed_driver` | PWM and direction sketches |
| L6470 dSPIN | stepper motion engine, daisy chain | `Parts.L6470`, kind `l6470` | own sketches |
| TPA3116D2 | 2 x 50 W class-D amplifier | `Parts.TPA3116D2`, kind `class_d_amp` | tone sketches, measured at the speaker |
| MQ-2/3/4/5/7/8/9/135 | gas sensor modules | `Parts.MQGasSensor`, kind `gas_sensor` | own sketch |
| GP2Y1010AU0F, GP2Y0A02YK0F, TEMT6000, NTC 10k, SCT-013 | dust, IR range, light, temperature, current modules | one class each, kinds `dust_sensor`, `ir_ranger`, `analog_module` | analog sketches |
| HLW8012, BL0942, CSE7766, PZEM-004T v3 | energy meters (pulse, UART, Modbus RTU) | one class each | own sketches |
| PMS7003, RDM6300, US-100, HLK-LD2450, LD2420 | particle sensor, RFID reader, ultrasonic, radars | one class each | PMS Library, NewPing; own sketches |
| INA3221, INA238, SPS30, AHT10, APDS-9930, MAX17043, LM75A, HM3301 | I2C sensors | `Sensors.*` and CHSM drivers, the `sensor` kind | own sketches; sensor bench |

## Microcontrollers

| Chip | State | Checked by |
|---|---|---|
| STM32H723ZG, STM32F722ZE, ATmega168, ATmega8, CH32V203C8, MK20DX256 (Teensy 3.2), MKL26Z64 (Teensy LC), Renesas RA6M4 (R7FA6M4AF) | finished | `target check`, UART tests, Arduino sketches where there is a core |
| PIC18F4550, PIC18F45K22, PIC16F887, PIC16F690, PIC16F628A, PIC16F1459 | finished, limits in the file's header | XC8 programs |
| EFR32MG24, EFR32MG21 | finished; each loads on its own | USART, SysTick, DEVINFO |
| LGT8F328P | finished as an ATmega328P with the LGT registers as plain memory | sketches built for the Uno |
| nRF54L15 | finished once its two new models (GRTC, GPIO) are built | `target check` |
| STM32C031C6, STM32C071RB, STM32U083RC | unfinished until their clock models are built | test programs with the model loaded at run time |
| AT32F435RG, XMC1100, Ambiq Apollo3, W600, BL602 | unfinished until their models are built (BL602 also needs interrupts in its core) | UART hello, timers, GPIO |
| dsPIC33CK256MP508 | unfinished: the core lacks the dsPIC33C instructions | an XC16 program without bit-field code |
| ESP32-S3, ESP32-S2 | unfinished: no FPU or PIE instructions (S3), no boot ROM, MMU and timers (S2) | bare-metal programs |
| PSoC 4, PSoC 5LP, N76E003, STC15W204S | unfinished: core only, or peripherals missing | smoke tests |
| AVR128DA48, Renesas RX63N, PIC32MX | not done: no AVR-Dx device, no RXv1 or MIPS32 core | |

## Wiring conventions

What matters when a part is wired in a `.repl` snippet or a `board.yaml`:

* **Expanders:** GPIO outputs `0..N-1` are the pin levels, output `N` is the interrupt (`N+1` the MCP23x17's INTB);
  inputs `0..N-1` drive a pin, input `N+n` releases pin `n`. LEDs wired to VCC on a PCF8574 need `invert: true`.
* **SPI parts without a chip select** (APA102, SK9822, TLC5940, Sharp memory LCD) sit on the AVR SPI at address `-1`
  (always selected).
* **Display control lines:** D/C is input 0 and RESET input 4 on most SPI displays; QSPI panels have CS on input 0 and
  RESET on input 1. The SSD1677's BUSY and the IT8951's HRDY are outputs.
* **SoftwareSerial parts** are fed from the AVR port's bus view (output `8+n`), not the latch view, which reads low
  before `begin()` and gives a false start bit.
* An MCU input that nothing drives reads low: leave no part's analog input (the DRV8302's OC_ADJ) undriven.
* QSPI panels run on the classic ESP32's SPI2 or SPI3 only; 256,000-baud radars and the 8E1 CSE7766 need a hardware
  UART.

## Libraries not installed

These parts were proven with sketches written from the data sheet; their usual library would be the better test:
TM16xx LEDs and Buttons and TM1650 (TM1640, TM1650), a TM1621 library, Adafruit RGB matrix Panel and Adafruit GFX (HUB75),
GFX Library for Arduino (QSPI panels; it needs the ESP32-S3), Adafruit DotStar (SK9822), GxEPD2 (SSD1677), Adafruit
SHARP Memory Display, SimpleFOCDrivers (DRV8316), Ponoor L6470, Cytron Motor Drivers, SCServo (STS3215), UTFT
(SSD1963), the `lgt8fx` core (LGT8F328P), and the Adafruit INA3221, INA237/238, AHTX0, Sensirion SPS30, SparkFun
MAX1704x and Grove HM3301 libraries.

## Known limits

* `BldcMotor` keeps a small current after a body diode stops conducting; the DRV8323 current-sense line can read high.
* The AVR timers' phase-correct PWM gives the wrong level at OCR 0 and TOP, which a PWM fan at full or zero duty shows.
* The nRF52840 I2S model does not keep FORMAT, so left-justified audio is not tested.
* ST7302: U8g2's driver writes outside the data sheet's ranges; only a sketch of its own passes.
