"""How the sensor bench tries a chip when its defaults do not fit, by the driver's name (see ``sensor_bench``)."""
from __future__ import annotations

from .sensor_bench import Case

# --- pressure --------------------------------------------------------------------------------------------------------
_PRESSURE = {
    "spa06_003": Case(chip="SPA06_003"),
    # The same chip inside: the model only needs the two names.
    "lps33hw": Case(chip="LPS22HB"),
    "lps35hw": Case(chip="LPS22HB"),
    # Fixed values for the first 15 s.
    "sgp30": Case(seconds=17),
    # Conditioning before the first measurement.
    "sgp41": Case(seconds=11),
    # A measurement every 2, 5 and 1 s.
    "scd30": Case(seconds=7, settle=3),
    "scd40": Case(seconds=8, settle=6),
    "scd41": Case(seconds=8, settle=6),
    "scd43": Case(seconds=8, settle=6),
    "stcc4": Case(seconds=4, settle=2.5),
    "sen54": Case(seconds=3, settle=2.5),
    "sen55": Case(seconds=3, settle=2.5),
    "sen66": Case(seconds=3, settle=2.5),
    "ccs811": Case(chip="CCS811", names={"eco2": "e_co2"}, seconds=3, settle=2.5),
    # The index is a whole number.
    "ens160": Case(values={"aqi": (2, 4)}, seconds=3, settle=2.5),
    "ens161": Case(values={"aqi": (2, 4)}, seconds=3, settle=2.5),
    "ags02ma": Case(seconds=5, settle=3.5),
    "pmsa003i": Case(seconds=3, settle=2),
}

# --- temperature -----------------------------------------------------------------------------------------------------
HOT = {"temperature": (310.4, 842.7)}                           # a thermocouple is for more than 80 degrees

_TEMPERATURE = {
    "tc74a0": Case(tolerance=1.0),                                                                # whole degrees, rounded down
    "emc2101": Case(tolerance={"temperature": 0.5, "external_temperature": 0.0625}),               # 1 and 0.125 degrees per step
    "max31855": Case(values=HOT, tolerance={"temperature": 0.125, "cold_junction_temperature": 0.032}),     # steps of 0.25 and 0.0625
    "max31856": Case(values=HOT, tolerance={"temperature": 0.01, "cold_junction_temperature": 0.01}),       # steps of 1/128 and 1/64
    "max31865": Case(values={"temperature": (-72.6, 214.3)}, tolerance=0.02),                      # 0.034 degrees per step
    "max31865_pt1000": Case(chip="MAX31865_PT1000", values={"temperature": (214.3, -72.6)}, tolerance=0.02),  # the same, below 0
    "mcp9600": Case(values=HOT, tolerance={"temperature": 0.1, "cold_junction_temperature": 0.032}),        # 2 uV and 1/16 degree
    "mcp9601": Case(values=HOT, tolerance={"temperature": 0.1, "cold_junction_temperature": 0.032}),
    "ms8607_pt": Case(chip="MS8607_PT", tolerance={"pressure": 0.02, "temperature": 0.02}),       # steps of 0.01
    "ms8607_rh": Case(chip="MS8607_RH"),
}

# --- motion ----------------------------------------------------------------------------------------------------------
HALF = 0.55                 # a thermometer of 1 degC per digit


def g(low, high):
    return {f"acceleration_{axis}": (low + n, high - n) for n, axis in enumerate("xyz")}


def field(low, high, unit=1.0):
    return {f"magnetic_field_{axis}": ((low + 7 * n) * unit, (high - 11 * n) * unit) for n, axis in enumerate("xyz")}


_MOTION = {
    # quaternion and linear acceleration have no value of their own in the model: checked by hand from the angles
    "bno055": Case(seconds=2.5, tolerance={"temperature": HALF},
                   skip=("quaternion_w", "quaternion_x", "quaternion_y", "quaternion_z", "linear_acceleration_x",
                         "linear_acceleration_y", "linear_acceleration_z", "calibration")),
    "bno085": Case(seconds=2.5, skip=("quaternion_i", "quaternion_j", "quaternion_k", "quaternion_real")),
    "qmc5883p": Case(values=field(-600, 650)),
    "qmc5883l": Case(values=field(-600, 650, 0.01)),        # these models take gauss
    "hmc5883l": Case(values=field(-100, 120, 0.01)),
    "mlx90393": Case(values=field(-3000, 3500)),
    "tmag5273a1": Case(values=field(-60000, 70000)),
    # 12 bits of 98 uT and of 1.1 degC
    "tlv493d": Case(tolerance={"temperature": 0.6}, values=field(-60000, 70000)),
    "mmc5603": Case(tolerance={"temperature": 0.45}),
    # AGC and magnitude have no physical counterpart; the model's are 128 * (90 - mT) / 60 = 32 and 2000
    "as5600": Case(skip=("agc", "magnitude"), values={"angle": (100.0, 222.0), "field_strength": (40.0, 75.0)}),
    "adxl375": Case(values=g(-70, 85)),
    "fxas21002": Case(tolerance={"temperature": HALF}),
    "lis331hh": Case(values=g(-17, 21)),
    "h3lis331dl": Case(values=g(-70, 85)),
    "lis2dh12": Case(),
    "lsm303dlhc_accelerometer": Case(chip="LSM303DLHC_Accelerometer"),
    # the model counts 1 mg per digit, ST's data sheet and driver 0.98 mg
    "lsm303agr_accelerometer": Case(chip="LSM303AGR_Accelerometer", tolerance={"acceleration_x": 0.04, "acceleration_y": 0.04,
                                                                               "acceleration_z": 0.04, "temperature": HALF}),
    "lsm9ds1_imu": Case(chip="LSM9DS1_IMU"),
    "lsm9ds0_gyroscope": Case(chip="LSM9DS0_Gyroscope"),
    "lsm9ds0_motion": Case(chip="LSM9DS0_Motion", values=field(-320, 350)),
    "lsm9ds1_magnetic": Case(chip="LSM9DS1_Magnetic"),
    "lsm303agr_magnetic": Case(chip="LSM303AGR_Magnetic"),
    "lsm303dlhc_magnetic": Case(chip="LSM303DLHC_Magnetic", values=field(-160, 150)),
}

# --- distance --------------------------------------------------------------------------------------------------------
CLOCK = {"year": (2031, 2047), "month": (3, 11), "day": (9, 27), "hours": (7, 19), "minutes": (12, 48), "seconds": (10, 20)}

_DISTANCE = {
    # half a step of the result: whole millimetres, and counts of 0.32 lx
    "vl53l0x": Case(tolerance=0.51, settle=1.5),
    "vl53l1x": Case(tolerance=0.51), "vl53l4cd": Case(tolerance=0.51), "vl53l4cx": Case(tolerance=0.51),
    "vl6180x": Case(tolerance={"distance": 0.51, "light": 0.17}),
    # the chip as ST's initialization leaves it: a frame a second, distances in quarters of a millimetre
    "vl53l5cx": Case(chip="VL53L5CX_PRELOADED", tolerance=0.3, skip=("nearest", "farthest", "zones"), seconds=2.5, settle=2.6),
    "vl53l7cx": Case(chip="VL53L7CX_PRELOADED", tolerance=0.3, skip=("nearest", "farthest", "zones"), seconds=2.5, settle=2.6),
    # whole millimetres, centimetres and degrees
    "tmf8801": Case(tolerance=0.51), "tmf8806": Case(tolerance=0.51),
    "lidarlite_v3": Case(chip="LIDARLITE_V3", tolerance=0.51), "lidarlite_v4": Case(chip="LIDARLITE_V4", tolerance=0.51),
    "rcwl1601": Case(tolerance=0.01),
    # masks: every bit has to be right
    "mpr121": Case(tolerance=0.1, values={"touched": (0x5A3, 0xA5C)}),
    "cap1188": Case(tolerance=0.1, values={"touched": (0x53, 0xAC)}),
    "at42qt1070": Case(tolerance=0.1, values={"touched": (0x53, 0x2C)}, seconds=2.0),
    # a count is 0.025 % of a plate; the resistance comes from two small differences, the temperature from steps of 1.6 degC
    "tsc2046": Case(tolerance={"x": 0.02, "y": 0.02, "touch_resistance": 2.0, "battery": 0.0025, "temperature": 1.6}),
    "seesaw_soil": Case(chip="SEESAW_SOIL", tolerance={"moisture": 0.51, "temperature": 0.001}),
    # a step of the result and a little: 0.125 mV, 2 mV, 3 nV (as mV), 19 uV and 38 uV
    "ads1115": Case(tolerance=0.0002), "ads1015": Case(tolerance=0.0021),
    "nau7802": Case(tolerance=0.0001, seconds=2.5),
    "ltc2471": Case(tolerance=0.00003), "ltc2473": Case(tolerance=0.00005),
    # the pulse moves the counts by 0.5 %; the temperature has steps of 1/16 degC
    "max30100": Case(tolerance={"temperature": 0.04}, settle=1.5),
    # clocks: whole numbers, seconds run on by up to 1.2 s until the last line; temperatures in steps of 1/4 degC and 1 K
    "ds3231": Case(chip="DS3231", tolerance={"seconds": 1.6, "temperature": 0.13}, skip=("set",), values=CLOCK, settle=1.0),
    "ds3232m": Case(chip="DS3232M", tolerance={"seconds": 1.6, "temperature": 0.13}, skip=("set",), values=CLOCK, settle=1.0),
    "cbc921": Case(tolerance={"seconds": 1.6, "temperature": 0.51}, values=CLOCK, settle=1.0),
}

# --- light -----------------------------------------------------------------------------------------------------------
WHITE = {"red": (100.0, 100.0), "green": (100.0, 100.0), "blue": (100.0, 100.0)}    # illuminance is that of a white thing

_LIGHT = {
    "tcs34725": Case(values=WHITE, skip=("red", "green", "blue")),                  # the driver's are parts of the sum
    "veml6075": Case(skip=("uv_index",)),                                          # follows from the two others
    "apds9960": Case(values=WHITE, skip=("red", "green", "blue")),
    "apds9999": Case(values=WHITE, skip=("red", "green", "blue")),
    "amg8833": Case(names={"smallest": "object_temperature", "largest": "object_temperature"},
                    values={"ambient_temperature": (21.0, 27.5)}),
    "mlx90632": Case(seconds=2.0, settle=1.6, values={"ambient_temperature": (21.0, 27.5)}),   # a result every 500 ms
    "mlx90614": Case(values={"ambient_temperature": (21.0, 27.5)}),
    "mlx90640": Case(seconds=2.0, settle=1.6, names={"smallest": "object_temperature", "largest": "object_temperature"},
                     values={"ambient_temperature": (21.0, 27.5)}),
}

# --- tmp102 ----------------------------------------------------------------------------------------------------------
_TMP102 = {
    "tmp102": Case(values={"temperature": (-27.3125, 121.0)}, tolerance={"temperature": 0.0625}),    # 12 bits, 0.0625 degC a bit
}

# --- max6675 ---------------------------------------------------------------------------------------------------------
_MAX6675 = {
    "max6675": Case(values={"temperature": (310.4, 842.7)}, tolerance={"temperature": 0.125}),     # steps of 0.25 degrees
}

# --- mcp3008 ---------------------------------------------------------------------------------------------------------
MCP3008_LSB = 5.0 / 1024                       # one step at VREF = 5 V; the code is the floor of 1024 * VIN / VREF

_MCP3008 = {
    "mcp3008": Case(tolerance={f"channel{n}": MCP3008_LSB for n in range(8)}),
}

# --- paj7620 ---------------------------------------------------------------------------------------------------------
_PAJ7620 = {
    # brightness and size are whole numbers in the registers
    "paj7620": Case(tolerance={"object_brightness": 0.5, "object_size": 0.5}),
}

# --- as3935 ----------------------------------------------------------------------------------------------------------
_AS3935 = {
    # strikes come from the storm variant (one every 0.5 s); the distance register only has the steps of the data sheet's
    # table, so the settings are two of them; the energy is a whole number
    "as3935": Case(chip="AS3935_STORM", values={"distance": (14, 31), "energy": (123456, 1500000)},
                   tolerance={"distance": 0.01, "energy": 0.5}),
}

# --- ina3221 ---------------------------------------------------------------------------------------------------------
_INA3221 = {
    # one step of the shunt voltage is 40 uV, 0.8 mA through 0.05 ohm; one step of the bus voltage 8 mV
    "ina3221": Case(tolerance={"current1": 0.0008, "current2": 0.0008, "current3": 0.0008,
                               "bus_voltage1": 0.008, "bus_voltage2": 0.008, "bus_voltage3": 0.008}),
}

# --- ina238 ----------------------------------------------------------------------------------------------------------
_INA238 = {
    # the model has no power of its own (the chip computes it from current and bus voltage): printed only.
    # Temperature: one step is 0.125 degC.
    "ina238": Case(skip=("power",), tolerance={"temperature": 0.125}),
}

# --- apds9930 --------------------------------------------------------------------------------------------------------
_APDS9930 = {
    # at gain 1x with CH1 = 0.3 CH0 the counts are full at about 4200 lx (the bench would try up to 3900): two settings well
    # inside; proximity counts are whole numbers
    "apds9930": Case(values={"illuminance": (850.0, 3100.0), "proximity": (123.0, 700.0)}),
}

# --- max17043 --------------------------------------------------------------------------------------------------------
_MAX17043 = {
    # one step of VCELL is 1.25 mV
    "max17043": Case(tolerance={"voltage": 0.00125}),
}

# --- lm75a -----------------------------------------------------------------------------------------------------------
_LM75A = {
    # one step is 0.125 degC
    "lm75a": Case(tolerance={"temperature": 0.125}),
}

# --- hm3301 ----------------------------------------------------------------------------------------------------------
_HM3301 = {
    # whole ug/m3: the settings are whole numbers
    "hm3301": Case(values={"pm1": (123.0, 456.0), "pm25": (234.0, 567.0), "pm10": (345.0, 678.0)}),
}

CASES: dict[str, Case] = {**_PRESSURE, **_TEMPERATURE, **_MOTION, **_DISTANCE, **_LIGHT, **_TMP102, **_MAX6675, **_MCP3008, **_PAJ7620, **_AS3935, **_INA3221, **_INA238, **_APDS9930, **_MAX17043, **_LM75A, **_HM3301}
