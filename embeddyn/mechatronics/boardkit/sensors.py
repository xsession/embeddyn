"""The sensor chips Renode has models for: their bus, usual I2C address and the physical values the Lab can set.

``sensors.json`` is generated from the models' sources: ``python -m embeddyn.mechatronics.boardkit.sensors <renode>``."""
from __future__ import annotations

import json
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

TABLE = Path(__file__).with_name("sensors.json")

# the address with its address pins as breakout boards leave them (datasheets)
_ADDRESS = {
    "ADS1015": 0x48, "ADS1115": 0x48, "ADXL345": 0x53, "AHT20": 0x38, "AK09916": 0x0C, "AK09918": 0x0C, "AMG8833": 0x69,
    "APDS9960": 0x39, "AS6221": 0x48, "BH1750": 0x23, "BMA400": 0x14, "BME280": 0x76, "BME680": 0x76, "BMI160": 0x68,
    "BMI270": 0x68, "BMI088_Accelerometer": 0x18, "BMI088_Gyroscope": 0x68, "BMM150": 0x10, "BMP180": 0x77, "BMP280": 0x76,
    "BNO055": 0x28, "CCS811": 0x5A, "DPS310": 0x77, "ENS160": 0x53, "HDC1080": 0x40, "HMC5883L": 0x1E, "HTS221": 0x5F,
    "HTU21D": 0x40, "ICM20948": 0x69, "INA219": 0x40, "INA226": 0x40, "INA228": 0x40, "INA260": 0x40, "LIS3DH": 0x18,
    "LIS2DH12": 0x18, "LIS2DW12": 0x18, "LIS3MDL": 0x1C, "LM75B": 0x48, "LPS22HB": 0x5C, "LPS25HB": 0x5C, "LSM6DSL": 0x6A,
    "LIS2DS12": 0x1E, "LPS28DFW": 0x5C, "BNO085": 0x4A, "ICM42688P": 0x68, "HS3001": 0x44, "IIS2MDC": 0x1E, "FXOS8700": 0x1F,
    "LSM9DS1_IMU": 0x6B, "LSM9DS1_Magnetic": 0x1E, "LSM303DLHC_Accelerometer": 0x19, "MMA8451Q": 0x1D, "ADXL355": 0x1D,
    "LSM303AGR_Accelerometer": 0x19, "LSM303AGR_Magnetic": 0x1E, "MAX17048": 0x36, "MAX30102": 0x57, "MAX30208": 0x50,
    "MCP9808": 0x18, "MLX90393": 0x0C, "MLX90614": 0x5A, "MMA8451": 0x1D, "MPU6050": 0x68, "MPU9250": 0x68, "MS5611": 0x77,
    "OPT3001": 0x44, "PCT2075": 0x37, "QMC5883L": 0x0D, "SCD30": 0x61, "SCD40": 0x62, "SGP30": 0x58, "SGP40": 0x59,
    "SHT31": 0x44, "SHT40": 0x44, "SHTC3": 0x70, "SI7210": 0x30, "SPL06_001": 0x76, "STTS22H": 0x3F, "TCS34725": 0x29,
    "TMP103": 0x70, "TMP108": 0x48, "TMP117": 0x48, "TSL2591": 0x29, "VCNL4040": 0x60, "VEML7700": 0x10, "VL53L0X": 0x29,
    "VL53L1X": 0x29, "VL53L4CD": 0x29, "VL6180X": 0x29, "ISM330DHCX": 0x6A, "LSM6DSOX": 0x6A, "LSM6DSO_IMU": 0x6A,
}
# (property name pattern, unit, lowest, highest, start, what one unit of the Lab's is in the model's)
_VALUES = (
    (r"Temperature", "degC", -40.0, 125.0, 22.0, 1.0), (r"Humidity", "%", 0.0, 100.0, 45.0, 1.0),
    (r"^Acceler?(ation)?[XYZ]$", "g", -3.0, 3.0, 0.0, 1.0), (r"^(AngularRate|Gyro|Rotation)[XYZ]$", "deg/s", -500.0, 500.0, 0.0, 1.0),
    (r"DistanceMm|Distance", "mm", 0.0, 4000.0, 200.0, 1.0), (r"Pressure", "", 0, 0, 0, 1.0),
    (r"Illuminance|Lux", "lx", 0.0, 2000.0, 300.0, 1.0), (r"CO2|Co2", "ppm", 400.0, 5000.0, 600.0, 1.0), (r"^TVOC$", "ppb", 0.0, 1187.0, 0.0, 1.0),
    (r"CellVoltage", "V", 2.5, 4.5, 3.7, 1.0), (r"Voltage", "V", -40.0, 40.0, 1.0, 1.0), (r"Current$", "A", -10.0, 10.0, 0.5, 1.0),
    (r"Magnetic", "", -200.0, 200.0, 0.0, 1.0), (r"Latitude", "deg", -90.0, 90.0, 0.0, 1.0), (r"Longitude", "deg", -180.0, 180.0, 0.0, 1.0),
    (r"Heart", "bpm", 30.0, 220.0, 70.0, 1.0), (r"SpO2", "%", 50.0, 100.0, 98.0, 1.0),
)
_SKIP = re.compile(r"Address|Threshold|Scale|Sensitiv|Default|Count|Width|Height|Sample|Rate$|Offset|Resolution|Gain|Id$|Period|"
                   r"Frequency|Noise|Frame|Index|Depth|Capacity|ADCValue|Measurement", re.I)


def describe(source: str) -> list[dict[str, Any]]:
    """The sensors a model's source file describes."""
    found = []
    classes = list(re.finditer(r"public (?:sealed )?(abstract )?class (\w+)\s*:\s*([^\n{]+)", source))
    bodies = {m[2]: (m[3], source[m.end():classes[n + 1].start() if n + 1 < len(classes) else len(source)]) for n, m in enumerate(classes)}
    for match in classes:
        name, bases = match[2], match[3]
        buses = [bus for bus, marker in (("i2c", "II2CPeripheral"), ("spi", "ISPIPeripheral")) if marker in bases]
        body, parent = bodies[name][1], re.match(r"\w+", bases)[0]
        if parent in bodies:                               # two dies of one package share a base class
            buses = buses or [bus for bus, marker in (("i2c", "II2CPeripheral"), ("spi", "ISPIPeripheral")) if marker in bodies[parent][0]]
            body += bodies[parent][1]
        constructor = re.search(rf"public {name}\(([^)]*)\)", body)
        needs = [a for a in (constructor[1] if constructor else "").split(",") if a.strip() and "=" not in a and "IMachine" not in a]
        if match[1] or not buses or needs:
            continue
        values: dict[str, list[Any]] = {}
        for prop in re.finditer(r"public (?:virtual |override )?(decimal|double|float|int) (\w+)\s*\{([^=;]*?\bget\b)", body):
            block = body[prop.end() - 3:prop.end() + 900].split("\n        }\n")[0].split("\n        public ")[0]
            if not re.search(r"(?<!private )(?<!protected )(?<!internal )\bset\b\s*[;{=]", block) or _SKIP.search(prop[2]):
                continue
            default = re.search(r"^[^\n]*\}\s*=\s*(-?[\d.]+)", block)
            rule = next((r for r in _VALUES if re.search(r[0], prop[2])), None)
            start = float(default[1]) if default else None
            if rule and rule[0] == "Pressure":
                pascal = re.search(r"\bPa\b|101325|100000", source) and not (start and start < 2000)
                row = [prop[2], "hPa", 1013.0, 900.0, 1100.0, 100.0 if pascal else 1.0]
                if start and start < 200:
                    row = [prop[2], "kPa", 101.3, 90.0, 110.0, 1.0]
            elif rule:
                row = [prop[2], rule[1], start if start is not None and rule[2] <= start <= rule[3] else rule[4], rule[2], rule[3], rule[5]]
            else:
                top = 10.0 ** len(str(int(abs(start or 99)))) if start else 100.0
                row = [prop[2], "", start or 0.0, 0.0 if (start or 0) >= 0 else -top, top, 1.0]
            values[re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", prop[2]).lower()] = row
        if values:
            if "acceleration_z" in values and values["acceleration_z"][2] == 0.0:
                values["acceleration_z"][2] = 1.0                  # lying flat
            space = re.findall(r"namespace ([\w.]+)", source[:match.start()])
            prefix = space[-1].removeprefix("Antmicro.Renode.Peripherals.") if space else "Sensors"
            found.append({"chip": name, "model": f"{prefix}.{name}", "buses": buses, "address": _ADDRESS.get(name), "values": values})
    return found


@lru_cache(maxsize=1)
def table() -> dict[str, dict[str, Any]]:
    return {row["chip"]: row for row in json.loads(TABLE.read_text(encoding="utf-8"))}


def find(text: str) -> str | None:
    """The table's chip for a part number: "BMP280-3" -> "BMP280"."""
    wanted = re.sub(r"[^A-Z0-9]", "", text.upper())
    best = ""
    for chip in table():
        stem = re.sub(r"[^A-Z0-9]", "", chip.split("_")[0].upper() if chip.endswith(("_IMU", "_Accelerometer")) else chip.upper())
        if len(stem) >= 4 and stem in wanted and len(stem) > len(re.sub(r"_.*", "", best)):
            best = chip
    return best or None


def generate(renode: Path) -> list[dict[str, Any]]:
    folder = renode / "src" / "Infrastructure" / "src" / "Emulator" / "Peripherals" / "Peripherals" / "Sensors"
    rows = [row for path in sorted(folder.rglob("*.cs")) for row in describe(path.read_text(encoding="utf-8-sig", errors="replace"))]
    return sorted({row["chip"]: row for row in rows}.values(), key=lambda row: row["chip"])


if __name__ == "__main__":
    rows = generate(Path(sys.argv[1]))
    TABLE.write_text("[\n" + ",\n".join(json.dumps(row) for row in rows) + "\n]\n", encoding="utf-8")
    print(f"{TABLE}: {len(rows)} sensors")
