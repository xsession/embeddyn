# Top-20 Arduino sensors (2025-2026): popularity and emulation details

Research date: 2026-11-27. Library facts come from the current `master` source files on GitHub, fetched on that date. Items marked **[UNVERIFIED]** come from the researcher's prior knowledge of datasheets and were not re-fetched in this session. Check them against the manufacturer datasheet before an emulator relies on them.

## Which 20 sensors rank highest?

### Takeaway
No public source gives per-library download counts or a sensor bestseller ranking for 2025-2026. The ranking below is built from three proxies: whether Wokwi ships a first-class simulated part, whether the sensor is in the best-selling Elegoo kits, and whether it has a dominant dedicated Arduino library. The top tier is clear: DHT11/22, HC-SR04, PIR HC-SR501, LDR, potentiometer/joystick, DS18B20, MPU6050 (GY-521), IR receiver, RC522, KY-040, HX711 and MQ-2. Ranks 13-20 are a judgement call.

### Cited Findings
- Wokwi's simulated sensor parts include HC-SR04 (`wokwi-hc-sr04`), DHT22 (`wokwi-dht22`), DS1307 RTC, PIR (`wokwi-pir-motion-sensor`), NTC analog temperature, DS18B20 (`wokwi-ds18b20`), BMP180 (`board-bmp180`), MPU6050 (`wokwi-mpu6050`), photoresistor/LDR (`wokwi-photoresistor-sensor`), MQ2 gas (`wokwi-gas-sensor`), HX711 (`wokwi-hx711`) and MFRC522 (`board-mfrc522`). Under input devices it lists the analog joystick, potentiometer and KY-040 rotary encoder, and under communications the IR receiver (`wokwi-ir-receiver`) — [Wokwi supported hardware](https://docs.wokwi.com/getting-started/supported-hardware)
- Wokwi has no listed part for BME280/BMP280, VL53L0X, ADXL345, HMC5883L/QMC5883L, BH1750, INA219, MAX30102 or SHT31. Its I2C sensors in this space are only BMP180 and MPU6050. Wokwi lets users build these as custom chips instead — [Wokwi supported hardware](https://docs.wokwi.com/getting-started/supported-hardware)
- Elegoo's upgraded "37 in 1 Sensor Modules Kit" listings name a joystick, relay, rotary encoder, DS1307 RTC, ultrasonic sensor, PIR sensor, flame sensor, linear Hall sensor, GY-521 (MPU6050) and LCD1602. An earlier v2.0 review lists temperature/humidity and magnetic sensors, an IR module, laser, joystick, ultrasonic, PIR, keypad and RTC. The exact contents differ between versions — [Elegoo 37-in-1 product page](https://us.elegoo.com/products/elegoo-37-in-1-sensor-kit); [Hackaday.io review](https://hackaday.io/project/175689-elegoo-37-sensor-kit)
- Elecrow's 37-in-1 kit, which is a different vendor, includes sound sensors, a tilt switch, a laser emitter and IR emitter/receiver modules — [Elecrow](https://www.elecrow.com/elecrow-37-in-1-sensors-module-kit-for-arduino.html)
- The Elegoo Mega 2560 "Most Complete" starter kit (200+ components) includes a photoresistor and tilt switch among its named parts. The search did not return a full module list — [Hackster listing](https://hackster.io/products/buy/34655); [Elegoo product page](https://elegoo.com/collections/all/products/elegoo-mega-2560-the-most-complete-starter-kit)
- Library Manager had 8,754 libraries at the end of 2025, with 1,218 added in 2025. The report does not publish per-library download counts — [Arduino blog, 2025 Open Source Report](https://blog.arduino.cc/2026/03/28/check-out-the-new-2025-arduino-open-source-report/); [eeNews Europe](https://www.eenewseurope.com/en/arduino-open-source-report-2025-ecosystem-growth/)
- Arduino developers have said download stats are hard to make meaningful because of bots, mirrors and CI traffic. That thread dates from 2019-2022 — [Arduino developers group](https://groups.google.com/a/arduino.cc/g/developers/c/_g-uvtqg1tg)

### Inferences
Proposed ranking. "W" means a Wokwi part exists, "K" means it is a common starter-kit item, and "L" names the dominant library.

| # | Sensor | Interface | Evidence | Library to emulate against |
|---|---|---|---|---|
| 1 | DHT11 / DHT22 (AM2302) | DHT single-wire (custom) | W (DHT22), K | Adafruit "DHT sensor library" |
| 2 | HC-SR04 ultrasonic | GPIO trig/echo pulse width | W, K | NewPing, or raw `pulseIn` |
| 3 | Potentiometer / analog joystick (KY-023) | Analog voltage (+ button GPIO) | W, K | `analogRead` |
| 4 | LDR / photoresistor | Analog voltage divider | W, K | `analogRead` |
| 5 | PIR HC-SR501 | Digital GPIO level | W, K | `digitalRead` |
| 6 | DS18B20 | Dallas 1-Wire | W, K (common add-on) | OneWire + DallasTemperature |
| 7 | MPU6050 (GY-521) | I2C 0x68/0x69 | W, K | Adafruit_MPU6050 (also MPU6050_light, I2Cdevlib) |
| 8 | IR receiver VS1838B / TSOP | Demodulated GPIO, NEC | W, K | IRremote |
| 9 | RFID RC522 | SPI mode 0 | W, K | MFRC522 (miguelbalboa) |
| 10 | Rotary encoder KY-040 | Quadrature GPIO + switch | W, K | Encoder (PJRC) or raw |
| 11 | HX711 load cell | 2-wire clocked serial | W | HX711 (bogde) |
| 12 | MQ-2 gas | Analog (+ comparator DO) | W, K-adjacent | `analogRead` / MQUnifiedsensor |
| 13 | BME280 / BMP280 | I2C 0x76/0x77 (also SPI) | very common breakout | Adafruit_BME280 / Adafruit_BMP280 |
| 14 | Soil moisture (resistive / capacitive v1.2) | Analog | common kit add-on | `analogRead` |
| 15 | Sound sensor (KY-037/KY-038) | Analog + comparator DO | K (37-in-1 kits) | `analogRead` / `digitalRead` |
| 16 | VL53L0X ToF | I2C 0x29 | popular breakout | Pololu VL53L0X / Adafruit_VL53L0X |
| 17 | BH1750 light | I2C 0x23/0x5C | popular breakout | BH1750 (claws) |
| 18 | ADXL345 | I2C 0x53/0x1D, SPI | popular breakout | Adafruit_ADXL345 |
| 19 | INA219 | I2C 0x40-0x4F | popular breakout | Adafruit_INA219 |
| 20 | MAX30102 / SHT31 / QMC5883L (tie) | I2C | popular breakouts | SparkFun MAX3010x / Adafruit_SHT31 / QMC5883LCompass |

- Ranks 1-12 have both a Wokwi part and kit presence, which is the strongest evidence available. Wokwi's choice of parts is itself a curated popularity signal.
- An emulator gets the most coverage per unit of effort from the analog and GPIO-level parts (3, 4, 5, 12, 14, 15). Each is just a voltage or level source.
- BMP180 (Wokwi part `board-bmp180`) is legacy but still simulated, so it may be worth emulating alongside BMP280/BME280.

### Gaps
- There is no quantitative 2025-2026 data: no Amazon/AliExpress bestseller ranks, no Library Manager download counts, and no Arduino Project Hub tag counts. Searches returned none, and Arduino's 2025 report gives totals only.
- The full contents of the Elegoo Most Complete kit could not be confirmed from a fetched page. From prior knowledge, Elegoo's Uno/Mega "Most Complete" kits include DHT11, HC-SR04, HC-SR501, GY-521, RC522, an IR receiver with remote, a sound sensor, a water-level sensor, a joystick, a photoresistor, a thermistor and an RTC **[UNVERIFIED]**.
- The official Arduino Starter Kit contents (TMP36, photoresistors, potentiometer, tilt sensor, piezo) were not fetched **[UNVERIFIED]**.

## Exact protocol timing (DHT, DS18B20, HC-SR04, HX711, NEC IR)

### Takeaway
The timings below come from the library code. An emulator has to satisfy each library's sampling windows, not only the datasheet's nominal values.

### Cited Findings

**DHT11/DHT22 (Adafruit DHT sensor library, `DHT.cpp`)**
- If `force` is false and less than 2000 ms (`MIN_INTERVAL`) has passed, the library returns the cached result. Start sequence: INPUT_PULLUP and wait 1 ms, then drive LOW for 1100 µs (DHT22/DHT21) or 20 ms (DHT11, datasheet ≥18 ms). It then releases to INPUT_PULLUP and waits `pullTime` (default 55 µs per the doc comment) — [DHT.cpp](https://raw.githubusercontent.com/adafruit/DHT-sensor-library/master/DHT.cpp)
- With interrupts off, the library expects a LOW response pulse and then a HIGH one. It then times 40 bits as LOW/HIGH pairs (80 pulses). Any level held for more than about 1000 µs (`_maxcycles`) is a timeout. A bit is 1 when the HIGH count is greater than the LOW count. The code comments give about 50 µs low, then about 28 µs high for a 0 or about 70 µs high for a 1. Data is 5 bytes, MSB first — [DHT.cpp](https://raw.githubusercontent.com/adafruit/DHT-sensor-library/master/DHT.cpp)
- Checksum: `data[4] == (data[0]+data[1]+data[2]+data[3]) & 0xFF` — [DHT.cpp](https://raw.githubusercontent.com/adafruit/DHT-sensor-library/master/DHT.cpp)
- Conversion:
  - DHT22/DHT21: humidity is `((d0<<8)|d1)*0.1`. Temperature is `(((d2&0x7F)<<8)|d3)*0.1`, negated if `d2&0x80` (sign-magnitude).
  - DHT11: humidity is `d0 + d1*0.1`. Temperature is `d2`, then if `d3&0x80` it becomes `-1-d2`, then `+(d3&0x0F)*0.1`.
  - DHT12: humidity `d0 + d1*0.1`, temperature `d2 + (d3&0x0F)*0.1`, negated if `d2&0x80`.
  — [DHT.cpp](https://raw.githubusercontent.com/adafruit/DHT-sensor-library/master/DHT.cpp)

**DS18B20 (PaulStoffregen OneWire + milesburton DallasTemperature)**
- Reset: hold low 480 µs, release, sample presence at +70 µs, then 410 µs recovery. Before resetting, the library waits up to about 250 µs for the bus to go high — [OneWire.cpp](https://raw.githubusercontent.com/PaulStoffregen/OneWire/master/OneWire.cpp)
- Write 1: low 10 µs, then high for 55 µs. Write 0: low 65 µs, then high for 5 µs. Read: low 3 µs, release, sample at +10 µs, then 53 µs recovery. The emulated device must therefore drive a 0 bit low until at least about 13-15 µs after the falling edge — [OneWire.cpp](https://raw.githubusercontent.com/PaulStoffregen/OneWire/master/OneWire.cpp)
- CRC8: Dallas/Maxim, init 0, LSB-first, reflected polynomial 0x8C (X^8+X^5+X^4+1) — [OneWire.cpp](https://raw.githubusercontent.com/PaulStoffregen/OneWire/master/OneWire.cpp)
- ROM commands: Search 0xF0, Alarm/conditional search 0xEC, Skip 0xCC, Match/Select 0x55 followed by an 8-byte ROM — [OneWire.cpp](https://raw.githubusercontent.com/PaulStoffregen/OneWire/master/OneWire.cpp)
- Function commands: Convert T 0x44, Read Scratchpad 0xBE, Write Scratchpad 0x4E, Copy Scratchpad 0x48, Recall E² 0xB8, Read Power Supply 0xB4 — [DallasTemperature.cpp](https://raw.githubusercontent.com/milesburton/Arduino-Temperature-Control-Library/master/DallasTemperature.cpp)
- Scratchpad (9 bytes): [0] TEMP_LSB, [1] TEMP_MSB, [2] TH, [3] TL, [4] CONFIG, [5] reserved, [6] COUNT_REMAIN, [7] COUNT_PER_C, [8] CRC — [DallasTemperature.cpp](https://raw.githubusercontent.com/milesburton/Arduino-Temperature-Control-Library/master/DallasTemperature.cpp)
- Resolution config bytes are 0x1F, 0x3F, 0x5F and 0x7F for 9, 10, 11 and 12 bits. The matching conversion waits are 94, 188, 375 and 750 ms. The library converts raw (shifted <<3) × 0.0078125, which is the same as raw16 × 0.0625 °C for a 12-bit DS18B20 — [DallasTemperature.cpp](https://raw.githubusercontent.com/milesburton/Arduino-Temperature-Control-Library/master/DallasTemperature.cpp)
- `begin()` searches the bus (with retries) and validates each ROM with CRC8 of bytes 0-6 against byte 7. It counts recognised families and checks parasite power with 0xB4. It flags power-on reset when scratchpad[0]=0x50, [1]=0x05 and [6]=0x0C (85 °C), and insufficient power when [0]=0xFF and [1]=0x07 — [DallasTemperature.cpp](https://raw.githubusercontent.com/milesburton/Arduino-Temperature-Control-Library/master/DallasTemperature.cpp)

**HX711 (bogde/HX711)**
- Ready when DOUT is LOW. The library reads 24 bits MSB first with `shiftIn` (1 µs delays per edge on fast CPUs), then sends extra PD_SCK pulses to select the next conversion: 1 for channel A gain 128, 3 for channel A gain 64, 2 for channel B gain 32. Interrupts are off so that PD_SCK high stays under 60 µs. The 24-bit value is sign-extended from bit 23 — [HX711.cpp](https://raw.githubusercontent.com/bogde/HX711/master/src/HX711.cpp)
- PD_SCK held high for more than 60 µs powers the chip down, and PD_SCK low powers it up. The library computes `get_value = avg - OFFSET` and `get_units = get_value/SCALE`, and `tare()` sets OFFSET — [HX711.cpp](https://raw.githubusercontent.com/bogde/HX711/master/src/HX711.cpp)

**NEC IR (IRremote decodes this; the VS1838B/TSOP outputs the demodulated signal active-low)**
- Frame: 9 ms burst, 4.5 ms space, then 32 bits as address, ~address, command, ~command, LSB first, then a 562.5 µs stop burst. A bit is a 562.5 µs burst followed by a 562.5 µs space (0, 1.125 ms total) or a 1.6875 ms space (1, 2.25 ms total). A frame lasts about 67.5 ms — [Altium NEC doc](https://techdocs.altium.com/display/FPGA/NEC%20Infrared%20Transmission%20Protocol); [Final Rewind](https://finalrewind.org/ir_codes/nec_protocol)
- Repeat code: 9 ms burst, 2.25 ms space, 562.5 µs burst, about every 108 ms while the key is held. One source says 110 ms — [Altium](https://techdocs.altium.com/display/FPGA/NEC%20Infrared%20Transmission%20Protocol); [CSDN](https://blog.csdn.net/lxc1014/article/details/8268421)
- Carrier is 38 kHz in most sources, 38.22 kHz in one — [DigiKey](https://www.digikey.com/en/maker/tutorials/2021/understanding-the-basics-of-infrared-communications); [Medium](https://medium.com/blueeast/nec-transmission-protocol-for-air-conditioners-67c8a698e633)

### Inferences
- An emulator receiver pin should output the envelope inverted: LOW during a burst and HIGH during a space. It does not need to model the 38 kHz carrier, because the receiver module demodulates it.
- For DHT22, after the host releases the line the sensor model should drive about 80 µs LOW and 80 µs HIGH (the response), then 40 × (50 µs LOW + 26-28 µs or 70 µs HIGH), then release. These are the datasheet nominal values **[UNVERIFIED]**. The library is tolerant because it only compares high against low.
- DHT11 sample frames: `d1` is usually 0 and `d3` holds the tenths. Real DHT11 parts report integer humidity.

### Gaps
- **HC-SR04 / NewPing**: both NewPing source URLs (Bitbucket wiki and a GitHub mirror) returned 404. From prior knowledge **[UNVERIFIED]**:
  - Trigger is LOW 4 µs, then HIGH 10 µs.
  - The module sends 8 × 40 kHz bursts and then raises ECHO. The echo HIGH width equals the round-trip time of flight (about 58 µs per cm).
  - NewPing `US_ROUNDTRIP_CM` is 57 and `US_ROUNDTRIP_IN` is 146. `MAX_SENSOR_DISTANCE` is 500 cm. The common echo timeout on a no-target return is about 38 ms.
  - Raw sketches use `pulseIn(echo, HIGH)` and `cm = us * 0.034 / 2`.
- The DS18B20 family code (0x28) and `DEVICE_DISCONNECTED_C` (-127) live in DallasTemperature.h, which was not fetched **[UNVERIFIED but well known]**. The other family codes recognised are DS18S20 0x10, DS1822 0x22, DS1825 0x3B and DS28EA00 0x42 **[UNVERIFIED]**.
- The exact tick tolerances in IRremote's NEC decoder (MARK_EXCESS, ±25% tolerance) were not fetched.

## Which ID registers do the libraries check, and what are the register maps and init sequences?

### Takeaway
Among the libraries fetched, Adafruit_BME280 (chip ID 0xD0 must be 0x60) and Adafruit_MPU6050 (WHO_AM_I 0x75 must be 0x68) refuse to start on a mismatched ID. The BH1750 library has no ID check, and MFRC522 only reports VersionReg. An emulator must return the exact ID bytes and calibration values, and must clear its status/reset bits on time.

### Cited Findings

**BME280 (Adafruit_BME280)**
- Default I2C address 0x77, alternate 0x76 — [Adafruit_BME280.h](https://raw.githubusercontent.com/adafruit/Adafruit_BME280_Library/master/Adafruit_BME280.h)
- Registers:
  - Calibration: T1 0x88, T2 0x8A, T3 0x8C, P1 0x8E … P9 0x9E (16-bit little-endian; T1 and P1 unsigned), H1 0xA1 (u8), H2 0xE1 (s16), H3 0xE3 (u8), H4 0xE4, H5 0xE5, H6 0xE7 (s8).
  - Identity and reset: CHIPID 0xD0, VERSION 0xD1, SOFTRESET 0xE0.
  - Control: CTRL_HUM 0xF2, STATUS 0xF3, CTRL_MEAS 0xF4, CONFIG 0xF5.
  - Data: PRESS 0xF7, TEMP 0xFA, HUM 0xFD.
  — [Adafruit_BME280.h](https://raw.githubusercontent.com/adafruit/Adafruit_BME280_Library/master/Adafruit_BME280.h)
- H4 = `((int8)reg[0xE4] << 4) | (reg[0xE5] & 0x0F)`; H5 = `((int8)reg[0xE6] << 4) | (reg[0xE5] >> 4)` — [Adafruit_BME280.cpp](https://raw.githubusercontent.com/adafruit/Adafruit_BME280_Library/master/Adafruit_BME280.cpp)
- `init()` steps:
  1. Read 0xD0 and require 0x60.
  2. Write 0xB6 to 0xE0, then delay 10 ms.
  3. Poll STATUS bit0 (im_update) until clear, with a 10 ms delay per poll.
  4. Read the calibration coefficients.
  5. Call `setSampling()`, which writes CTRL_MEAS = sleep, CTRL_HUM, CONFIG, then CTRL_MEAS.
  6. Delay 100 ms.
  Defaults are normal mode (0b11) with ×16 oversampling (0b101) for T, P and H, filter off, standby 0.5 ms. That gives CTRL_HUM=0x05, CONFIG=0x00, CTRL_MEAS=0xB7 (derived) — [Adafruit_BME280.cpp](https://raw.githubusercontent.com/adafruit/Adafruit_BME280_Library/master/Adafruit_BME280.cpp); [Adafruit_BME280.h](https://raw.githubusercontent.com/adafruit/Adafruit_BME280_Library/master/Adafruit_BME280.h)
- Data reads: temperature and pressure are 24-bit big-endian values `>> 4` (20-bit). Humidity is 16-bit. In forced mode the library polls STATUS bit 0x08 (measuring) with a 2 s timeout — [Adafruit_BME280.cpp](https://raw.githubusercontent.com/adafruit/Adafruit_BME280_Library/master/Adafruit_BME280.cpp)
- Compensation (Bosch integer formulas as coded):
  - Temperature:
    - `var1 = ((adc_T/8 - T1*2)*T2)/2048`
    - `var2 = (((adc_T/16 - T1)^2)/4096*T3)/16384`
    - `t_fine = var1 + var2`
    - `T = (t_fine*5+128)/256/100` °C
  - Pressure: the 64-bit Bosch routine, result `/256.0` Pa.
  - Humidity: the Bosch v_x1 routine clamped to [0, 419430400], result `/4096/1024` %RH.
  The full expansion is reproduced from the source summary — [Adafruit_BME280.cpp](https://raw.githubusercontent.com/adafruit/Adafruit_BME280_Library/master/Adafruit_BME280.cpp)

**MPU6050 (Adafruit_MPU6050)**
- Address 0x68 (AD0 low; 0x69 when high). WHO_AM_I is at 0x75 and must equal 0x68 (`MPU6050_DEVICE_ID`) — [Adafruit_MPU6050.h](https://raw.githubusercontent.com/adafruit/Adafruit_MPU6050/master/Adafruit_MPU6050.h)
- Registers: SMPLRT_DIV 0x19, CONFIG 0x1A, GYRO_CONFIG 0x1B, ACCEL_CONFIG 0x1C, MOT_THR 0x1F, MOT_DUR 0x20, INT_PIN_CFG 0x37, INT_ENABLE 0x38, INT_STATUS 0x3A, ACCEL_OUT 0x3B (14-byte burst), TEMP 0x41/0x42, SIGNAL_PATH_RESET 0x68, USER_CTRL 0x6A, PWR_MGMT_1 0x6B, PWR_MGMT_2 0x6C, WHO_AM_I 0x75 — [Adafruit_MPU6050.h](https://raw.githubusercontent.com/adafruit/Adafruit_MPU6050/master/Adafruit_MPU6050.h)
- Init steps:
  1. Set PWR_MGMT_1 bit7 (reset) and poll until it clears. An emulator must self-clear this bit.
  2. Wait 100 ms, write SIGNAL_PATH_RESET=0x07, wait 100 ms.
  3. SMPLRT_DIV=0.
  4. DLPF 260 Hz.
  5. Gyro ±500 °/s.
  6. Accel ±2 g.
  7. PWR_MGMT_1=0x01 (PLL with gyro X reference), then wait 100 ms.
  — [Adafruit_MPU6050.cpp](https://raw.githubusercontent.com/adafruit/Adafruit_MPU6050/master/Adafruit_MPU6050.cpp)
- Burst order: AX, AY, AZ, T, GX, GY, GZ, each big-endian int16 — [Adafruit_MPU6050.cpp](https://raw.githubusercontent.com/adafruit/Adafruit_MPU6050/master/Adafruit_MPU6050.cpp)
- Scales:
  - Accel LSB/g: 16384 (±2 g), 8192 (±4 g), 4096 (±8 g), 2048 (±16 g).
  - Gyro LSB/(°/s): 131 (±250), 65.5 (±500), 32.8 (±1000), 16.4 (±2000).
  - Temperature: `raw/340 + 36.53` °C.
  — [Adafruit_MPU6050.cpp](https://raw.githubusercontent.com/adafruit/Adafruit_MPU6050/master/Adafruit_MPU6050.cpp)

**MFRC522 RFID (miguelbalboa/rfid)**
- SPI mode 0, MSB first, manual active-low CS. The write address byte is `reg` (bit7=0). The read address byte is `0x80|reg`, followed by a dummy 0. The library uses `reg` values already shifted left by 1 in its enum, so on the wire the address byte is `(addr<<1)` **[UNVERIFIED shift; enum is in the header]** — [MFRC522.cpp](https://raw.githubusercontent.com/miguelbalboa/rfid/master/src/MFRC522.cpp)
- `PCD_Init` steps:
  1. Hard reset via the RST pin, waiting 50 ms, or a soft reset (poll the PowerDown bit).
  2. TxModeReg=0, RxModeReg=0, ModWidthReg=0x26.
  3. TModeReg=0x80, TPrescalerReg=0xA9, TReloadRegH/L=0x03/0xE8 (about 25 ms timeout).
  4. TxASKReg=0x40, ModeReg=0x3D (CRC preset 0x6363).
  5. Antenna on: TxControlReg |= 0x03.
  — [MFRC522.cpp](https://raw.githubusercontent.com/miguelbalboa/rfid/master/src/MFRC522.cpp)
- VersionReg values recognised: 0x88 (clone), 0x90 (v0.0), 0x91 (v1.0), 0x92 (v2.0), 0x12 (counterfeit). 0x00/0xFF means a communication failure. There is no hard fail, only printing — [MFRC522.cpp](https://raw.githubusercontent.com/miguelbalboa/rfid/master/src/MFRC522.cpp)
- Transceive flow:
  1. Idle, clear ComIrqReg (0x7F), flush FIFO, write the data, set BitFramingReg.
  2. Write the Transceive command and set StartSend (0x80).
  3. Wait for ComIrqReg & 0x30 (Rx/Idle). Bit 0x01 means timer timeout.
  4. Check ErrorReg & 0x13 for errors; 0x08 is CollErr.
  5. Read FIFOLevelReg/FIFODataReg, and ControlReg&7 for the last-byte bits.
  — [MFRC522.cpp](https://raw.githubusercontent.com/miguelbalboa/rfid/master/src/MFRC522.cpp)
- Card detection and select:
  - REQA is 7 bits and must return a 2-byte ATQA.
  - Anticollision uses NVB `(index<<4)+txLastBits`. Select uses NVB 0x70 + 4 UID bytes + BCC (XOR) + CRC_A computed by the chip's CalcCRC, polling DivIrqReg bit 0x04.
  - SAK is 3 bytes with CRC. SAK bit 0x04 means the cascade continues.
  — [MFRC522.cpp](https://raw.githubusercontent.com/miguelbalboa/rfid/master/src/MFRC522.cpp)

**BH1750 (claws/BH1750)**
- `begin()` does no ID check. Success depends only on I2C ACK. MTreg is set by writing two bytes, `0x40|(MT>>5)` and `0x60|(MT&0x1F)` (range 31-254, default 69). The library reads 2 bytes big-endian and computes lux as `raw × (69/MT)`, halved in HIGH_RES_MODE_2, then `/BH1750_CONV_FACTOR`. Measurement time is 120×MT/69 ms typical (180 max) in high-res mode and 16×MT/69 ms (24 max) in low-res mode — [BH1750.cpp](https://raw.githubusercontent.com/claws/BH1750/master/src/BH1750.cpp)
- The fetch summary also quoted a constructor comment naming 0x76/0x72 as addresses. That contradicts the well-known 0x23/0x5C and is probably a summarizer error. Treat it as unreliable.

### Inferences
- Libraries that only probe for an I2C ACK (BH1750, many INA219 and analog sensors) are the easiest to emulate. Libraries that check an ID (BME280, MPU6050, ADXL345, VL53L0X, QMC5883L) need exact ID bytes. Libraries that busy-wait on self-clearing bits (BME280 STATUS im_update, MPU6050 PWR_MGMT_1 reset, MFRC522 PowerDown and ComIrq) hang if the emulator never clears the bit.
- To round-trip known values through the BME280 compensation, the simplest approach is to store a real calibration dump in the emulator and invert the Bosch formulas numerically to generate raw ADC values.

### Gaps
The following were not fetched in this session. All are **[UNVERIFIED]**, from prior datasheet and library knowledge.
- **BMP280**: same register map as BME280 without humidity. Chip ID 0xD0 = 0x58, address 0x76/0x77, and Adafruit_BMP280 checks the ID.
- **BMP180**: ID 0xD0 = 0x55, address 0x77.
- **ADXL345**:
  - Addresses 0x53 (ALT low) and 0x1D. DEVID is at 0x00 = 0xE5, checked by Adafruit_ADXL345 `begin()`.
  - Registers: POWER_CTL 0x2D (write 0x08 to measure), DATA_FORMAT 0x31, BW_RATE 0x2C, DATAX0 0x32 (6 bytes little-endian).
  - SPI is mode 3. Scale is 4 mg/LSB in full-res mode.
- **HMC5883L**:
  - Address 0x1E. ID registers 0x0A-0x0C = 'H','4','3'.
  - Data at 0x03 in X, Z, Y order, big-endian. Mode register 0x02 (0x00 = continuous).
- **QMC5883L**:
  - Address 0x0D. Chip ID register 0x0D = 0xFF.
  - Data at 0x00 in X, Y, Z order, little-endian; status at 0x06.
  - Control 0x09; set/reset period 0x0B = 0x01.
  - Most cheap "GY-271" boards now ship QMC5883L, not HMC5883L.
- **BH1750**:
  - Address 0x23 (ADDR low) or 0x5C.
  - Opcodes: 0x01 power on, 0x07 reset, 0x10/0x11/0x13 continuous H/H2/L, 0x20/0x21/0x23 one-time.
  - Conversion factor 1.2.
- **INA219**:
  - Address 0x40-0x4F. No ID register.
  - Registers: config 0x00 (POR 0x399F), shunt V 0x01 (10 µV/LSB), bus V 0x02 (bits 15:3 × 4 mV), power 0x03, current 0x04, calibration 0x05.
  - Adafruit's default calibration for 32 V/2 A writes 4096.
- **VL53L0X**:
  - Address 0x29.
  - Pololu `init()` checks the model ID register 0xC0 = 0xEE. Adafruit also checks 0xC1 = 0xAA and 0xC2 = 0x10.
  - Init is a long undocumented register-blob sequence (ST API "tuning settings"). Emulating it means following the Pololu library's exact writes and the reads of 0x83/0x91/SPAD info.
- **MAX30102**:
  - Address 0x57. PART_ID 0xFF = 0x15 (checked by SparkFun MAX3010x).
  - FIFO pointers 0x04-0x06 and FIFO data 0x07 (3 bytes per channel, 18-bit).
- **SHT31**:
  - Address 0x44/0x45. Command-based, with no register map.
  - Commands: 0x2400 single-shot high repeatability (no clock stretch), soft reset 0x30A2, status 0xF32D.
  - Reply is T(2)+CRC, RH(2)+CRC. CRC8 uses polynomial 0x31 with init 0xFF.
  - T = -45 + 175·raw/65535; RH = 100·raw/65535.
- **SHT3x / AHT20 / DHT20**: AHT20/DHT20 (address 0x38) are increasingly replacing DHT11 in 2025-era kits. This could not be confirmed with a source.
- **KY-040 rotary encoder**:
  - CLK = A and DT = B, Gray-coded quadrature with 20 detents per revolution, plus SW active-low with a pull-up.
  - Common hobby modules produce one full quadrature cycle per detent (4 edges).
- **Analog modules**:
  - Most use an LM393 comparator for DO, with the threshold set by a trimpot: MQ-2, sound KY-037/038, soil moisture, LDR modules.
  - LDR module DO is typically active-low when bright, but polarity varies by module.
  - Capacitive soil sensor v1.2 outputs about 2.8 V dry down to about 1.2 V wet at 5 V.
  - The MQ-2 needs a heater warm-up time (24-48 h burn-in on the datasheet). MQUnifiedsensor uses the Rs/R0 power-law `ppm = a·(Rs/R0)^b`, with MQ-2 LPG a≈574.25, b≈-2.222.
- **HC-SR501 PIR**: output HIGH (3.3 V) for 0.3 s-5 min depending on the trimpot, in retrigger mode (H jumper) or single-trigger mode (L jumper). Power-on settle time is about 60 s.
- The Pololu VL53L0X and IRremote source files were not fetched because of the tool-call budget.
