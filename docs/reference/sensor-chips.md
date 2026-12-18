# Sensor chips and CHSM device modules

Every chip here has two halves that are checked against each other: a **model** in Renode (`Peripherals/Sensors`, `Peripherals/Parts`)
written from the data sheet, and a **driver** that a firmware runs, written in CHSM. A test sets values in the model and the firmware
has to read the same values back, within the part's resolution.

How to add a chip, step by step, is the `sensor-chips` agent skill (`agents/hermes/skills/embedded-emulation/sensor-chips/SKILL.md`;
`/add-sensor` in Claude Code). Its mechanical part is three commands:

```bash
embeddyn mechatronics sensor new TMP102 -c temperature:degC:-40:125 --address 0x48 --kind word -o work/tmp102
embeddyn mechatronics sensor try work/tmp102      # the bench on the work folder, nothing built
embeddyn mechatronics sensor add work/tmp102      # into Renode's tree, the CHSM module, sensor_cases.py and the chip lists
```

`new` writes a model, a driver and a `cases.py` that pass the bench together as they are; their register layout is a skeleton, and
every place that needs a fact of the part says `TODO(data sheet)`. `add` refuses while one is left, or when a class, file or driver
of that name exists (`--replace` to overwrite).

## The sensor machine: 190 drivers

`externals/chsm/languages/c/modules/devices/sensor` is one state machine for all of them. A chip is a table of constant steps (writes,
reads, checks, pauses) and a decode function in `src/chips/<family>.c`; `list_chips.py` writes the list in `inc/sensor_chips.h`.

```bash
make -C examples/mechatronics/sensors                      # sensors-l476.elf: every driver, on an STM32L476
python -m embeddyn.mechatronics.sensor_bench               # all drivers against their models; or name some
```

The bench reads the models' `[Chip]` and `[Measures]` attributes (collected in `boardkit/sensors.json`), sets two values in each
channel's range and compares what the firmware prints. The exceptions are in `embeddyn/mechatronics/sensor_cases.py`, each tolerance
with its reason. The first 178 all pass; of the twelve added by the [popular-parts batches](parts-added.md)
(MAX6675, MCP3008, PAJ7620, AS3935, INA3221, INA238, SPS30, AHT10, APDS-9930, MAX17043, LM75A, HM3301), SPS30 and
AHT10 have no bench case yet and are checked by their Arduino sketches only.

| Family | Chips |
|---|---|
| Temperature, humidity | ADT7410, AHT10, AHT20, AM2301B, AM2315(C), AM2320/1, DHT20, EMC2101, HDC1008/1080/302x, HTS221, HTU21D, HTU31, LM73, LM75A, MCP9808, MS8607, PCT2075, SHT30, SHT4x, SHTC3, SI7021, TC74, TMP006/007/102/117/119/468 |
| Thermocouples, RTD | MAX6675, MAX31855, MAX31856, MAX31865 (PT100, PT1000), MCP9600/9601 |
| Pressure | BMP085/180/280/388/390/58x, BME280/680/688, DPS310, LPS22HB/25HB/28DFW/33HW/35HW, MPL115A2, MPL3115A2, MPRLS, SPA06-003 |
| Gas, particles | AGS02MA, CCS811, ENS160/161, PMSA003I, SCD30/40/41/43, SEN54/55/66, SGP30/40/41, SPS30, HM3301, STCC4 |
| Motion | ADXL343/345/375, BNO055/085, FXAS21002, FXOS8700, H3LIS331DL, ICM20649/20948, ISM330DHCX, L3GD20H, LIS2DH12, LIS331HH, LIS3DH, LSM303AGR/DLHC, LSM6DS3/33/3TRC/DSL/DSO/DSO32/DSOX, LSM9DS0/DS1, MMA8451, MPU6050, MSA301/311 |
| Magnetic | AS5600, HMC5883L, LIS2MDL, LIS3MDL, MLX90393, MMC5603, QMC5883L/P, TMAG5273 |
| Light, colour, UV | AS7262/7331/7341/7343, BH1750, LTR303/329/390, MAX44009, OPT4048, SI1145, TCS3430/3448/34725, TSL2561/2585/2591, VEML6075, VEML7700 |
| Proximity, distance, gesture | APDS-9930, APDS9960, APDS9999, LIDAR-Lite v3/v4, RCWL-1601, TMF8801/8806, VCNL4010/4020/4030/4040/4200, VL53L0X/L1X/L4CD/L4CX/L5CX/L7CX, VL6180X, PAJ7620 (gesture) |
| Thermal | AMG8833, MLX90614, MLX90632, MLX90640 |
| Touch, analog front ends | AT42QT1070, CAP1188, MPR121, Seesaw soil, TSC2046, ADS1015/1115, LTC2471/2473, MCP3008, NAU7802 |
| Power | INA3221, INA238 (current and voltage), MAX17043 (fuel gauge) |
| Others | MAX30100 (pulse oximeter), AS3935 (lightning), DS3231, DS3232M, CBC921 (clocks) |

Not covered by a driver: VEML6070 (it answers on two addresses, one driver has one; the model is there) and TLV493D (its driver
would have to write back factory bits it reads, which constant steps cannot). The VL53L5CX/L7CX drivers start where ST's
`vl53l5cx_init()` leaves the chip; they cannot upload its firmware.

## CHSM's own device modules

`externals/chsm/languages/c/modules/devices` also has a state machine per chip. `examples/mechatronics/chsm-devices` runs one of them,
as it is, with the I2C and SPI masters below it; `tests/mechatronics/test_chsm_device_modules.py` runs each against its model
(opt-in: `RENODE_BIN` and `make -C examples/mechatronics/chsm-devices`).

| Module | Model | What is checked |
|---|---|---|
| LTC2471 | `Sensors.LTC2471` | 0.75 V of 1.25 V reads 39322 |
| LM73 | `Sensors.LM73` | 31.25 °C |
| SHT30 | `Parts.SHT31` | 27.5 °C, 61.5 %RH |
| TMP468 | `Sensors.TMP468` | four remote channels, with the n-factor the module writes |
| FRAM (MB85RC1MT) | `I2C.MB85RC1MT` | 300 bytes written and read back across the 64 KB boundary |
| DAC8565 | `Parts.DAC8565` | two sets of four outputs; the voltages at the end |

What was found in them:

* **LM73**: the module's first read comes before the chip's first conversion ends, so its first value is the power-on 0x7FFC
  (255.97 °C). The values after it are right.
* **TMP468**: it wrote numbers of composite states that the generator does not number, and its unit test is a draft that does not
  build against the module; the module is fixed, the test is left out of the CMake build.
* **SHT30**: wrong header and signal class; fixed.
* **DAC8565**: the machine never sent anything; rewritten (the first three channels into their buffers, the last one loads all four).
* VCNL4040, CBC921 and ADS1115 are unfinished drafts upstream; the other device folders have no code. Those chips are served by the
  sensor machine above, and SSD1306 by the display models.
