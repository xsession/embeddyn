# Arduino actuators and output devices: top-20 ranking and emulation details (2025-2026)

Method note: library facts below were read directly from the current library sources on GitHub (raw files fetched
2026-11-27) and are quoted by file. GitHub star counts were read from the GitHub API the same day. Items marked
"[std datasheet, not re-fetched]" are standard datasheet values given from reference knowledge, not checked against a
fetched document in this session; the report writer should treat them as such (see Gaps).

## Which 20 rank highest (starter kits, library stats, Wokwi part usage, bestseller lists)?

### Takeaway
No public per-library download counts exist (Arduino's 2025 Open Source Report gives totals only), so the ranking
combines four proxies: (1) presence in mainstream starter kits, (2) a first-class part in the Wokwi simulator,
(3) GitHub stars of the go-to driver library, (4) retailer catalog presence. The SG90 servo, 16x2 LCD (I2C
backpack and parallel), WS2812B, SSD1306 OLED, relay module, buzzers, RGB LED, 28BYJ-48+ULN2003, TM1637 and
MAX7219 hold the top tier on all proxies.

### Cited Findings
- Arduino Library Manager had 8,754 libraries at end of 2025 (1,218 added in 2025); the report gives no
  per-library download ranking — [Arduino blog, 2025 Open Source Report](https://blog.arduino.cc/2026/03/28/check-out-the-new-2025-arduino-open-source-report/); [eeNews Europe](https://www.eenewseurope.com/en/arduino-open-source-report-2025-ecosystem-growth/)
- Wokwi's parts reference lists these output parts as first-class simulated parts: wokwi-servo, wokwi-stepper-motor,
  wokwi-biaxial-stepper, wokwi-a4988, wokwi-buzzer, wokwi-relay-module, wokwi-ks2e-m-dc5 (relay), wokwi-lcd1602,
  wokwi-lcd2004, board-ssd1306, board-grove-oled-sh1107, wokwi-ili9341, wokwi-nokia-5110-screen, wokwi-7segment,
  wokwi-tm1637-7segment, wokwi-max7219-matrix, wokwi-led, wokwi-rgb-led, wokwi-led-bar-graph, wokwi-led-matrix,
  wokwi-led-ring, wokwi-led-strip, wokwi-neopixel, wokwi-74hc595. No DC motor/H-bridge, PCA9685, DFPlayer, ST7735,
  TMC2209 or solenoid part is listed — [wokwi-docs sidebars.js](https://github.com/wokwi/wokwi-docs/blob/main/sidebars.js)
- Starter kits repeatedly contain SG90 servo, stepper + ULN2003 board, LCD1602, 5 V relay, active and passive
  buzzers — [search summary of Elecrow/Adeept/SunFounder kit listings](https://littlebirdelectronics.com.au/products/elecrow-uno-r3-starter-kit-with-mulity-modules-for-arduino); [Adeept LCD1602 kit](https://uk.robotshop.com/products/adeept-lcd1602-starter-kit-uno-nano)
- SunFounder Inventor Lab Kit includes active + passive buzzer, 4-digit 7-segment display, LCD1602, L293D, DC motor,
  fan, pump, relay module, RGB LED — [SunFounder kit contents](https://docs.sunfounder.com/projects/inventor-lab-kit/en/latest/lessons/1.2_what_inclued.html)
- GitHub stars (2026-11-27, API): FastLED 7540; u8g2 6774; TFT_eSPI 4982; Adafruit_NeoPixel 3439;
  ThingPulse esp8266-oled-ssd1306 2186; Adafruit_SSD1306 2127; johnrickman/LiquidCrystal_I2C 737;
  Adafruit-ST7735 717; TMCStepper 611; Adafruit-PWM-Servo-Driver 548; Adafruit_ILI9341 508; wayoda/LedControl 500;
  MD_Parola 497; avishorp/TM1637 484; DFRobotDFPlayerMini 399; arduino-libraries/Servo 333;
  arduino-libraries/LiquidCrystal 304; waspinator/AccelStepper (mirror) 219; ESP32Servo 212; arduino-libraries/Stepper 125
  — [GitHub API, e.g. adafruit/Adafruit_NeoPixel](https://github.com/adafruit/Adafruit_NeoPixel), [FastLED](https://github.com/FastLED/FastLED), [Servo](https://github.com/arduino-libraries/Servo)
- Note: Servo, Stepper, LiquidCrystal ship bundled with the Arduino IDE, so their low star counts understate use.
  FastLED is described as the largest LED library while Adafruit NeoPixel is the common beginner choice —
  [docs.arduino.cc libraries](https://docs.arduino.cc/libraries/)
- Retailer catalogs stock SG90, WS2812B rings/matrices, 0.91"/0.96" SSD1306 OLEDs and 1/2-ch relay modules as
  standard items; no 2025 Amazon/AliExpress sales ranking was found — [scccltd catalog](https://scccltd.com/collections/arduino?page=2); [Galaxus best sellers (Arduino brand)](https://www.galaxus.ch/en/s1/producttype/toplist/brand/electronics-modules-2625/arduino-15693)

### Inferences
Ranked list (evidence: K = in mainstream starter kits, W = Wokwi first-class part, S = library stars/bundled, R = retail staple):

| # | Device | Evidence | Interface | Library |
|---|---|---|---|---|
| 1 | SG90 micro servo (MG90S/MG996R same protocol) | K W S(bundled) R | 50 Hz PWM pulse | Servo (ESP32Servo on ESP32) |
| 2 | 16x2 LCD HD44780 + PCF8574 I2C backpack | K W(i2c mode) S(737) R | I2C 0x27/0x3F | LiquidCrystal_I2C |
| 3 | WS2812B / NeoPixel strip, ring, matrix | K W S(3439/7540) R | 1-wire 800 kHz NRZ | Adafruit_NeoPixel, FastLED |
| 4 | SSD1306 0.96" 128x64 OLED (I2C; also 128x32) | W S(2127, u8g2 6774) R | I2C 0x3C | Adafruit_SSD1306, U8g2 |
| 5 | Relay module 1/2/4-ch (5 V, opto) | K W R | digital GPIO (often active LOW) | none (digitalWrite) |
| 6 | Buzzer active / passive | K W R | GPIO / tone() square wave | built-in tone() |
| 7 | RGB LED (common cathode/anode) and plain LEDs | K W | 3x PWM (analogWrite) | none |
| 8 | 16x2 LCD HD44780 parallel 4-bit | K W S(bundled) | 6 GPIO | LiquidCrystal |
| 9 | 28BYJ-48 + ULN2003 | K W(generic stepper) S(bundled) | 4 GPIO phase sequence | Stepper, AccelStepper |
| 10 | DC motor + L298N / L293D | K | 2 dir + PWM enable | none (or AFMotor) |
| 11 | TM1637 4-digit 7-segment | K W S(484) R | 2-wire CLK/DIO | TM1637Display |
| 12 | MAX7219 8x8 matrix / 8-digit 7-seg | K W S(500, MD_Parola 497) R | SPI-like 16-bit frames | LedControl, MD_Parola/MD_MAX72XX |
| 13 | 4-digit/1-digit 7-segment direct + 74HC595 | K W | GPIO / shift register | none / SevSeg |
| 14 | NEMA17 + A4988 / DRV8825 | W(a4988) R | STEP/DIR | AccelStepper |
| 15 | ILI9341 2.4"/2.8" TFT (SPI, often touch) | W S(508; TFT_eSPI 4982) | SPI | Adafruit_ILI9341, TFT_eSPI |
| 16 | PCA9685 16-ch servo/PWM driver | S(548) R | I2C 0x40 | Adafruit_PWMServoDriver |
| 17 | ST7735 1.8" TFT | S(717) R | SPI | Adafruit_ST7735 |
| 18 | DFPlayer Mini MP3 | S(399) R | UART 9600 8N1 | DFRobotDFPlayerMini |
| 19 | TB6612FNG dual H-bridge | R | 2 dir + PWM + STBY | none / SparkFun lib |
| 20 | MOSFET module (IRF520/IRLZ44N/AOD4184) driving solenoid, pump, fan, LED strip; coin vibration motor | K(pump/fan/motor) R | PWM GPIO | none |

Honourable mentions just outside: TMC2209 (UART, popular in 3D-printer/robotics, TMCStepper 611 stars),
APA102/DotStar (SPI LED), Nokia 5110 (PCD8544), LCD2004, SH1106 OLED, 74HC595 itself.
- Ranking order within the top tier is judgment; positions 14-20 are lower-confidence than 1-13.
- Devices with no library (relay, buzzer, RGB LED, MOSFET, H-bridge) are emulated as pin-level loads; no protocol
  decoding is needed, only GPIO/PWM observation.

### Gaps
- No public 2025-2026 download counts for Arduino libraries were found; Amazon/AliExpress best-seller pages were not
  retrievable (Elegoo product page returned HTTP 429, Medium review 403), so exact kit contents of the Elegoo "Most
  Complete" kit are not cited here.
- Wokwi does not publish per-part usage statistics; presence in its parts list is the only Wokwi evidence.

## Exact protocol details and timing for each, plus device I2C addresses

### Takeaway
All library-side behavior (init sequences, frame formats, register maps, timing constants) was confirmed from the
library sources and is summarized per device below; these define exactly what an emulator will see on the pins.

### Cited Findings

**Hobby servo (SG90/MG996R) — Arduino Servo**
- `MIN_PULSE_WIDTH 544`, `MAX_PULSE_WIDTH 2400`, `DEFAULT_PULSE_WIDTH 1500` µs, `REFRESH_INTERVAL 20000` µs (50 Hz),
  `SERVOS_PER_TIMER 12` — [Servo.h](https://github.com/arduino-libraries/Servo/blob/master/src/Servo.h)
- AVR implementation uses a 16-bit timer with prescaler 8 (`TCCR1B = _BV(CS11)`); `usToTicks(us) = F_CPU_MHz*us/8`
  (0.5 µs ticks at 16 MHz); servos on a timer are pulsed one after another via OCRnA compare interrupts, then the
  frame is padded to 20 ms — [avr/Servo.cpp](https://github.com/arduino-libraries/Servo/blob/master/src/avr/Servo.cpp)
- Wokwi servo: 0-180° with hard stops — [Wokwi servo docs](https://docs.wokwi.com/parts/wokwi-servo)

**Stepper 28BYJ-48 + ULN2003 — Stepper / AccelStepper**
- Stepper library 2-wire sequence 01,11,10,00; 4-wire full-step sequence 1010, 0110, 0101, 1001 on pins 1..4;
  `step_delay = 60e6 / number_of_steps / rpm` µs — [Stepper.cpp](https://github.com/arduino-libraries/Stepper/blob/master/src/Stepper.cpp)
- 28BYJ-48 gearing: measured 63.68395:1 (nominal 64:1) → 2038 full steps / 4076 half steps per output rev (nominal
  2048/4096); some "28BYJ-48" variants are 1:16 (512 steps) — [Arduino forum](https://forum.arduino.cc/t/28byj-48-steps-per-revolution/876716); [splitflap motor info](https://github.com/scottbez1/splitflap/wiki/Motor-info)

**NEMA17 + A4988 / DRV8825 / TMC2209 (STEP/DIR)**
- A4988: STEP high and low min 1 µs each; setup 200 ns, hold 200 ns — [A4988 datasheet](https://mail.galexander.org/kossel/A4988-Datasheet.pdf)
- DRV8825: STEP high and low min 1.9 µs; setup/hold 650 ns; max step frequency 250 kHz — [TI DRV8825 datasheet](https://ti.com/document-viewer/drv8825/datasheet)
- TMC2209: secondary source gives ~100 ns min pulse widths and 20 ns DIR setup (unverified against Trinamic) — [applied-ee step/dir notes](https://applied-ee.github.io/embedded/docs/motor-control/stepper-motors/step-direction-interface/); primary: [TMC2209 datasheet rev1.08](https://wcm-cce.cldnet.analog.com/media/en/technical-documentation/data-sheets/TMC2209_datasheet_rev1.08.pdf)
- Wokwi A4988: MS1-3 default low (full step); 200 steps/rev 1.8° motor; VMOT not simulated — [Wokwi A4988](https://docs.wokwi.com/parts/wokwi-a4988); stepper `gearRatio` attribute — [Wokwi stepper](https://docs.wokwi.com/parts/wokwi-stepper-motor)

**TMC2209 UART — TMCStepper**
- Write datagram: `{SYNC(0x05), slave_address, reg|TMC_WRITE(0x80), D31..24, D23..16, D15..8, D7..0, CRC}` (8 bytes);
  reads are 4-byte requests answered by 8-byte replies, library scans for sync pattern `0x05 0xFF reg`;
  CRC8 polynomial 0x07 computed LSB-first per byte — [TMC2208Stepper.cpp](https://github.com/teemuatlut/TMCStepper/blob/master/src/source/TMC2208Stepper.cpp)
- Register addresses: GCONF 0x00, IOIN 0x06, FACTORY_CONF 0x07, VACTUAL 0x22, MSCURACT 0x6B, CHOPCONF 0x6C,
  DRV_STATUS 0x6F, PWMCONF 0x70, PWM_SCALE 0x71 (TMC2208 set); TMC2209 adds TCOOLTHRS/SGTHRS 0x40, SG_RESULT 0x41,
  COOLCONF 0x42 — [TMC2208_bitfields.h](https://github.com/teemuatlut/TMCStepper/blob/master/src/source/TMC2208_bitfields.h); [TMC2209_bitfields.h](https://github.com/teemuatlut/TMCStepper/blob/master/src/source/TMC2209_bitfields.h)

**DC motor H-bridges**
- TB6612FNG: IN1=H,IN2=L → CW; IN1=L,IN2=H → CCW; H,H → short brake; L,L (PWM H) → stop/coast (outputs off);
  PWM low in drive state → short brake; STBY=L → standby, outputs high-Z — [TB6612FNG datasheet](https://tams-www.informatik.uni-hamburg.de/lehre/2019ss/vorlesung/es/doc/tb6612fng.pdf); [SparkFun guide](https://learn.sparkfun.com/tutorials/tb6612fng-hookup-guide/board-overview); [Pololu truth tables](https://www.pololu.com/docs/0J15/2)
- L298N uses BJTs and drops ~1.4 V; TB6612FNG has a low-current standby mode L298N lacks — [DroneBot Workshop](https://dronebotworkshop.com/tb6612fng-h-bridge/)

**WS2812B / NeoPixel**
- Bit period 1.25 µs (800 kHz); T0H 0.4 µs, T1H 0.8 µs (±150 ns); reset ≥50 µs on old parts, >280 µs on V4+/V5/V6
  (newer parts: T0H 220-380 ns, T1H 580 ns-1 µs); one widely copied datasheet has wrong 0.35/0.9 µs values —
  [Arrow WS2812B article](https://www.arrow.com/en/research-and-events/articles/protocol-for-the-ws2812b-programmable-led); [Tom Verbeure reset note](https://tomverbeure.github.io/2019/10/13/WS2812B_Reset_Old_and_New.html); [WS2812B-V6 datasheet](https://www.tinytronics.nl/product_files/000438_WS2812B-V6_datasheet.pdf)
- Adafruit_NeoPixel colour-order constants: NEO_GRB transmits G,R,B (default for WS2812B), NEO_RGB, NEO_RGBW, NEO_GRBW;
  NEO_KHZ800 = 0x0000, NEO_KHZ400 = 0x0100 — [Adafruit_NeoPixel.h](https://github.com/adafruit/Adafruit_NeoPixel/blob/master/Adafruit_NeoPixel.h); Wokwi example uses `NEO_GRB + NEO_KHZ800` — [Wokwi neopixel](https://docs.wokwi.com/parts/wokwi-neopixel)

**HD44780 16x2 parallel — LiquidCrystal**
- Init: wait 50 ms; write4bits(0x3), 4.5 ms; 0x3, 4.5 ms; 0x3, 150 µs; 0x2 (enter 4-bit); then FUNCTIONSET, DISPLAYCONTROL
  (on, cursor off, blink off), clear, ENTRYMODESET (left, no shift) — [LiquidCrystal.cpp](https://github.com/arduino-libraries/LiquidCrystal/blob/master/src/LiquidCrystal.cpp)
- pulseEnable: E low 1 µs, high 1 µs ("must be >450 ns"), low then 100 µs settle ("commands need >37 µs") — same file
- Instruction set constants: CLEARDISPLAY 0x01, RETURNHOME 0x02, ENTRYMODESET 0x04 (ENTRYLEFT 0x02, SHIFTINCREMENT
  0x01), DISPLAYCONTROL 0x08 (DISPLAYON 0x04, CURSORON 0x02, BLINKON 0x01), CURSORSHIFT 0x10 (DISPLAYMOVE 0x08,
  MOVERIGHT 0x04), FUNCTIONSET 0x20 (8BITMODE 0x10, 2LINE 0x08, 5x10DOTS 0x04), SETCGRAMADDR 0x40, SETDDRAMADDR 0x80;
  clear/home followed by 2000 µs delay — [LiquidCrystal_I2C.h/.cpp](https://github.com/johnrickman/LiquidCrystal_I2C/blob/master/LiquidCrystal_I2C.h)

**HD44780 via PCF8574 backpack — LiquidCrystal_I2C**
- Expander bit mapping: P0 = RS (`Rs B00000001`), P1 = RW (`Rw B00000010`), P2 = E (`En B00000100`), P3 = backlight
  (`LCD_BACKLIGHT 0x08`), P4-P7 = D4-D7 (nibble sent as `value<<4` / `0x03<<4`); each nibble is written, then
  written again with En set and cleared (pulseEnable) — [LiquidCrystal_I2C.cpp](https://github.com/johnrickman/LiquidCrystal_I2C/blob/master/LiquidCrystal_I2C.cpp)
- Same 0x3,0x3,0x3,0x2 init with 4.5 ms/4.5 ms/150 µs delays, preceded by 50 ms + 1000 ms waits — same file
- Wokwi default LCD1602 I2C address 0x27 — [Wokwi lcd1602](https://docs.wokwi.com/parts/wokwi-lcd1602)

**SSD1306 OLED — Adafruit_SSD1306**
- I2C control bytes: 0x00 before a command (Co=0, D/C=0), 0x40 before display data; data split into WIRE_MAX chunks
  each prefixed 0x40 — [Adafruit_SSD1306.cpp](https://github.com/adafruit/Adafruit_SSD1306/blob/master/Adafruit_SSD1306.cpp)
- Default address when none given: 0x3C if HEIGHT==32 else 0x3D (sketches nearly always pass 0x3C); Wokwi default 0x3C
  — same file; [Wokwi ssd1306](https://docs.wokwi.com/parts/board-ssd1306)
- begin() init: AE; D5 80; A8 (H-1); D3 00; 40; 8D 14 (switchcap; 10 if ext VCC); 20 00 (horizontal addressing);
  A1 (SEGREMAP|1); C8; DA comPins (0x02 for 128x32, 0x12 for 128x64); 81 contrast (0x8F for 128x32, 0xCF for
  128x64 switchcap); D9 F1 (22 ext); DB 40; A4; A6; 2E; AF — same file
- display(): 22 00 FF (page range) then 21 00 (W-1) (column range), then the whole buffer; buffer layout
  `buffer[x + (y/8)*WIDTH]`, bit = y&7 (vertical bytes, LSB top) — same file; full command constants in
  [Adafruit_SSD1306.h](https://github.com/adafruit/Adafruit_SSD1306/blob/master/Adafruit_SSD1306.h) (scroll 0x26/0x27/0x29/0x2A/0x2E/0x2F/0xA3)

**TM1637 — TM1637Display**
- Bit-banged open-drain (pinMode OUTPUT = drive low, INPUT = release high), LSB-first, 8 bits then a 9th clock for
  ACK (chip pulls DIO low); default bitDelay 100 µs per half phase — [TM1637Display.cpp](https://github.com/avishorp/TM1637/blob/master/TM1637Display.cpp)
- setSegments: [start] 0x40 (data command, auto-increment) [stop]; [start] 0xC0+pos then N segment bytes [stop];
  [start] 0x80 | (on?0x08:0) | brightness(0-7) [stop]. Segment byte bit0..6 = a..g, bit7 = colon/DP — same file
- Wokwi: protocol resembles I2C but is incompatible — [Wokwi tm1637](https://docs.wokwi.com/parts/wokwi-tm1637-7segment)

**MAX7219 — LedControl**
- 16-bit frame per device = opcode byte then data byte, MSB first via shiftOut; for a chain the library shifts
  2×N bytes with device 0's bytes last (nearest the MCU), then raises CS (LOAD) to latch — [LedControl.cpp](https://github.com/wayoda/LedControl/blob/master/src/LedControl.cpp)
- Registers: NOOP 0, DIGIT0-7 1-8, DECODEMODE 9, INTENSITY 10, SCANLIMIT 11, SHUTDOWN 12, DISPLAYTEST 15;
  init writes DISPLAYTEST 0, SCANLIMIT 7, DECODEMODE 0, clears, SHUTDOWN 0 (shut down until user calls shutdown(false))
  — same file

**PCA9685 — Adafruit_PWMServoDriver**
- Default address 0x40; MODE1 0x00, MODE2 0x01, SUBADR1-3 0x02-0x04, ALLCALLADR 0x05, LED0_ON_L 0x06 ..
  LED0_OFF_H 0x09 (4 regs per channel, LEDn at 0x06+4n), ALL_LED 0xFA-0xFD, PRE_SCALE 0xFE, TESTMODE 0xFF;
  MODE1 bits RESTART 0x80, EXTCLK 0x40, AI 0x20, SLEEP 0x10; MODE2 INVRT 0x10, OCH 0x08, OUTDRV 0x04 — [Adafruit_PWMServoDriver.h](https://github.com/adafruit/Adafruit-PWM-Servo-Driver-Library/blob/master/Adafruit_PWMServoDriver.h)
- Oscillator 25 MHz; `prescale = round(osc/(freq*4096)) - 1`, clamped 3..255; prescaler is written only while
  SLEEP set; then MODE1 = old | RESTART | AI. setPWM(n,on,off) 12-bit ticks; 4096 in ON or OFF = full on/off —
  [Adafruit_PWMServoDriver.cpp](https://github.com/adafruit/Adafruit-PWM-Servo-Driver-Library/blob/master/Adafruit_PWMServoDriver.cpp)

**DFPlayer Mini — DFRobotDFPlayerMini**
- 10-byte frame: 0x7E, 0xFF (version), 0x06 (length), CMD, ACK(0/1), PARAM_H, PARAM_L, CHK_H, CHK_L, 0xEF;
  checksum = −(sum of bytes 1..6) as 16-bit — [DFRobotDFPlayerMini.h/.cpp](https://github.com/DFRobot/DFRobotDFPlayerMini/blob/master/DFRobotDFPlayerMini.cpp)
- Commands used: 0x01 next, 0x02 previous, 0x03 play(n), 0x06 volume, 0x07 EQ (0 normal..5 bass), 0x08 loop(n),
  0x09 output device (1 U-disk, 2 SD, 3 AUX, 4 sleep, 5 flash), 0x0A sleep, 0x0C reset, 0x0D start, 0x0E pause,
  0x0F playFolder(folder,file), 0x11 enableLoopAll, 0x12 playMp3Folder — same file
- Received event codes in library: card inserted/removed/online, play finished, error (Busy, Sleeping, wrong stack,
  checksum mismatch, file index out, file mismatch, advertise) — same file

**Buzzer**
- Passive buzzer driven by `tone(pin, freq, ms)`; Wokwi offers "smooth" mode for single-frequency tones —
  [Wokwi buzzer](https://docs.wokwi.com/parts/wokwi-buzzer)

### Inferences
Standard datasheet values not re-fetched this session ([std datasheet, not re-fetched]):
- PCF8574 address 0x20-0x27 (A2..A0), PCF8574A 0x38-0x3F; hence backpacks are 0x27 or 0x3F with all jumpers open.
- HD44780 execution time ~37 µs for most instructions, 1.52 ms for clear/home; DDRAM row 2 starts at 0x40
  (LiquidCrystal row offsets 0x00, 0x40, 0x14, 0x54 for 20x4).
- SSD1306 addressing modes via 0x20: 00 horizontal, 01 vertical, 02 page (page mode uses B0-B7 page select and
  00-0F/10-1F column nibbles); SPI mode uses a D/C pin instead of control bytes.
- MAX7219 max serial clock 10 MHz; DIN sampled on CLK rising edge; data latched on LOAD rising edge.
- L298N truth table: ENA=H with IN1≠IN2 drives; IN1=IN2 with ENA=H → fast motor stop (brake); ENA=L → free run;
  speed by PWM on ENA. L293D same logic per half-bridge pair.
- APA102: SPI (clock+data), start frame 32 zero bits, per LED 0b111xxxxx (5-bit global brightness) then B,G,R,
  end frame ≥ n/2 clock edges.
- ILI9341/ST7735: SPI + D/C pin; window via CASET 0x2A / RASET 0x2B, write via RAMWR 0x2C, RGB565 pixels, MADCTL 0x36
  for rotation; ILI9341 240x320, ST7735 128x160.
- DFPlayer UART 9600 baud 8N1; BUSY pin low while playing.
- TMC2209 slave address 0-3 from MS1/MS2 pins; single-wire half-duplex PDN_UART; IHOLD_IRUN 0x10, TPOWERDOWN 0x11,
  TSTEP 0x12, TPWMTHRS 0x13, GSTAT 0x01, IFCNT 0x02.
- Relay modules: most opto-isolated blue modules are active LOW (IN=LOW energizes coil).

### Gaps
- TMC2209 STEP timing and full register list were not confirmed from the Trinamic PDF in this session.
- L298N truth table was not found in a fetched source (see std datasheet item above).
- Exact WS2812B timing differs between vendor revisions and clones (SK6812, WS2812C); an emulator should accept a
  tolerance band (e.g. threshold around 0.6 µs high time) rather than exact values.

## What physical models (e.g. servo slew rate, DC motor first-order model) are reasonable for simulation?

### Takeaway
Rate-limited first-order position tracking is adequate for servos (SG90 ~0.10 s/60° at 4.8 V, MG996R
0.14-0.19 s/60°); steppers are best modelled as an integer step/microstep counter (with optional missed-step
logic above a max step rate); DC motors as a first-order speed model; displays as frame buffers mirroring
controller RAM.

### Cited Findings
- SG90: 1.8 kgf·cm stall torque at 4.8 V, 0.10 s/60°; dead band 10 µs in one copy, 1 µs in another —
  [SG90 datasheet (NKUST copy)](https://bit.nkust.edu.tw/~csshieh/teach/111A/mc/datasheet/SG90.pdf); [SG92R datasheet](https://cse.unl.edu/~jfalkinburg/cse_courses/2019/236/SG92R_servo_datasheet.pdf); [UTokyo SG90 copy](https://www.brain.rcast.u-tokyo.ac.jp/aad/wp-content/uploads/2024/12/SG90_a.pdf)
- MG996R: 9.4 kgf·cm at 4.8 V / 11 kgf·cm at 6 V; 0.17 s/60° (4.8 V), 0.14 s/60° (6 V); dead band 5 µs; retailer
  versions say 0.19/0.15 s/60° and 1 µs — [MG996R datasheet (Scribd)](https://www.scribd.com/document/504958171/ServoMG996R); [DatasheetCafe](https://www.datasheetcafe.com/mg996r-datasheet-digital-servo/)
- Wokwi models the servo as 0-180° with hard stops — [Wokwi servo](https://docs.wokwi.com/parts/wokwi-servo)
- Wokwi stepper: 200 steps/rev default, gearRatio attribute, displays steps or angle; A4988 microstep via MS1-3 —
  [Wokwi stepper](https://docs.wokwi.com/parts/wokwi-stepper-motor); [Wokwi A4988](https://docs.wokwi.com/parts/wokwi-a4988)
- 28BYJ-48: 2038/4076 steps per rev (measured gear 63.68395:1) — [splitflap motor info](https://github.com/scottbez1/splitflap/wiki/Motor-info)
- DRV8825 max 250 kHz step rate; A4988-style 1 µs pulses can be missed by DRV8825 — [applied-ee](https://applied-ee.github.io/embedded/docs/motor-control/stepper-motors/step-direction-interface/)
- L298N ~1.4 V drop (BJT) vs MOSFET TB6612FNG — [DroneBot Workshop](https://dronebotworkshop.com/tb6612fng-h-bridge/)

### Inferences
- Servo: target angle θ* = map(pulse, 544..2400 µs → 0..180°) (Arduino convention; real SG90 often travels less
  than 180° over that range). Ignore changes smaller than dead band. θ moves toward θ* at ω_max = 60°/0.10 s
  = 600 °/s (SG90, 4.8 V) or ~350-430 °/s (MG996R), optionally with first-order smoothing (τ ≈ 20-40 ms) near the
  target. Loss of pulses for > ~1 frame → hold position (analog servos de-energize). Current: idle ~10 mA, moving
  100-250 mA, stall ~650 mA (SG90) / ~2.5 A (MG996R) — these current figures are typical forum/vendor values,
  not cited above.
- Continuous-rotation servo (FS90R/MG996R-360): pulse width maps to speed, 1500 µs = stop.
- Stepper: integer position counter; on each STEP rising edge, pos += dir ? +1 : −1 scaled by microstep
  (A4988: full/half/1/4/1/8/1/16; DRV8825 up to 1/32; TMC2209 up to 1/256 interpolated). For ULN2003, decode phase
  pattern (4-coil state) and step by ±1 when the pattern advances one position in the 8-state half-step table;
  invalid jumps = missed step. Optional: pull-out step-rate limit (28BYJ-48 practical max ~15 RPM at 5 V; NEMA17
  depends on load) to model stalls. EN high (A4988/DRV8825, active low) → coils off, position free.
- DC motor: first-order speed model τ·dω/dt = K·V_eff − ω, V_eff = duty·(Vs − V_drop), V_drop ≈ 1.4-2 V for L298N,
  ≈0 for TB6612/MOSFET; brake state forces ω → 0 with short τ, coast decays with mechanical τ. Optional
  second-order electrical (L di/dt = V − Ri − Ke·ω) when current sensing is needed.
- Relay: coil state with ~5-10 ms pull-in/release delay and contact bounce optional; solenoid/vibration motor:
  on/off (or PWM-averaged) with first-order spin-up.
- Buzzer: active → on/off at fixed ~2.3 kHz; passive → measure toggle frequency on pin.
- WS2812/APA102: array of N colour tuples, latched on reset gap (WS2812) or end frame (APA102); pass-through of extra
  bits to the next LED.
- HD44780: 80-byte DDRAM, 64-byte CGRAM (8 custom chars), address counter, entry mode, display/cursor/blink flags,
  4/8-bit nibble state machine, busy flag (time-based); render 16x2 view with row offsets.
- SSD1306: 128x(32|64) bits = 8 (or 4) pages × 128 bytes GDDRAM, column/page pointers, addressing mode,
  remap/scan flags, contrast, display-on, invert.
- TM1637: 6 display registers, brightness 0-7 + on flag, auto/fixed address mode; key-scan read (0x42) rarely used.
- MAX7219: per device 8 digit registers + decode/intensity/scanlimit/shutdown/test; cascaded shift register of 16 bits
  per device.
- PCA9685: 16 channels × (ON, OFF) 12-bit counts at f = 25 MHz / (4096 × (prescale+1)); output waveform derived;
  feeds servo model directly.
- DFPlayer: state machine (stopped/playing/paused), current track, volume 0-30, EQ, device; emits 0x3D "finished"
  frame after a simulated track duration; BUSY pin.

### Gaps
- No primary source found for servo time-constant (τ) or SG90 current figures; values above are engineering estimates.
- No authoritative per-model DC motor constants for the typical yellow "TT" gear motor were collected.
