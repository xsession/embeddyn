---
name: sensor-chips
description: Add a sensor chip to embeddyn precisely - the Renode model from its data sheet, the CHSM state machine driver, and the bench that runs one against the other. Use for "add support for <part number>", for a list of breakout boards, or to repair a model a real driver does not accept.
version: 1.1.0
platforms: [linux]
metadata:
  hermes:
    tags: [embedded, renode, sensor, i2c, spi, chsm, statechart]
    category: embedded-emulation
---

# A sensor chip: model, driver, proof

A chip is supported when three things exist and agree:

| What | Where |
|---|---|
| the **model**, what the chip does on the bus | `Sensors/<Family>.cs` in Renode (`src/Infrastructure/src/Emulator/Peripherals/Peripherals/`) |
| the **driver**, what a firmware does with it | `externals/chsm/languages/c/modules/devices/sensor/src/chips/<family>.c` |
| the **bench** says they agree | `python -m embeddyn.mechatronics.sensor_bench` |

Three commands do the mechanical part; the facts stay yours:

| Command | Does |
|---|---|
| `embeddyn mechatronics sensor new PART -c name:unit:low:high ... --address 0x48 [--kind word] [--bus spi] -o WORK` | a model, a driver and `cases.py` in a work folder that already pass the bench together; every place that needs a fact of the part says `TODO(data sheet)` |
| `embeddyn mechatronics sensor try WORK` | the bench on the work folder (Renode compiles the model, the firmware is built with only this driver); lists the marks left |
| `embeddyn mechatronics sensor add WORK` | refuses while marks are left or names clash; else the model into Renode's tree (`Sensors/` or `Parts/` by its namespace), the driver into `src/chips/`, the cases into `sensor_cases.py` as a section of their own, then `sensor_chips.h` and `boardkit/sensors.json` |

The driver has no state machine of its own. All chips share CHSM's *sensor* machine (`modules/devices/sensor/doc/sensor.html`,
open it in the States workspace): find, configure, measure, rest, sleep, offline and retry. A chip is data for it.

## The rule that makes it precise

The bench only proves that model and driver agree. If both repeat the same wrong fact, it still says "ok". So:

1. **Every number comes from a source you have open**: the data sheet, or a driver that runs on real hardware (the maker's, Linux
   `drivers/iio`, Zephyr `drivers/sensor`, Adafruit's library). Never from memory alone. Memory says *where to look*.
2. **Model and driver take the numbers separately.** Write the driver from a driver source or the data sheet's flow chart, the
   model from the register tables and the conversion formula, solved for the raw value. Do not derive one from the other.
3. **Two sources for the facts that are usually wrong**: identity register *and its address*, byte order, justification of the
   data (12 bits left or right in 16), sign, LSB size in the range that is set, command and CRC polynomial/start, time of a
   conversion, what resets to a value other than 0.
4. A fact no source gives is **said**: "not stated in the data sheet" in the model's summary, and in your report.
   Invented calibration constants are fine when the chip's formula is applied to them (each real chip has its own anyway).

## Steps

### 1. Collect the facts

For each chip, before any code: addresses (with the address pins as the breakout board leaves them), identity, reset values that
are not 0, how a measurement is started and recognised as done, its time, the output registers and the formula to physical units,
the range, what the interrupt pin does, checksum. Note the source of each.

### 2. The model

Start with `sensor new`: one `-c` for each value, in the driver's order (`-c temperature:degC:-40:125 -c humidity:%RH:0:100`),
`--kind register` (8-bit registers) or `--kind word` (16-bit registers behind a pointer), `--bus spi` for an SPI part, and
`--family Sensirion` when the files will hold sister parts too. Then replace the skeleton's register layout with the part's, mark
by mark; for a command chip change the base to `CommandChip` by hand.

Pick the base in `Sensors/SensorChip.cs` and derive from it:

| Base | For |
|---|---|
| `RegisterChip` | 8-bit registers behind an address byte; I2C and SPI |
| `WordChip` | 16-bit registers behind a pointer that stays (TI and relatives); `lowByteFirst` for Vishay and others |
| `CommandChip` | commands of 1 or 2 bytes, answers with CRC-8 (Sensirion and others) |
| `SensorChip` | anything else |

```csharp
/// <summary>
/// Maker and part, what it measures, range, addresses. Then the registers this model has, the modes, the times, and at
/// the end what is NOT modelled.
/// </summary>
[Chip("PARTNAME", 0x48)]                        // usual address; 0 for a chip that only has SPI
[Chip("SISTER", 0x48, "variant=SISTER")]        // parts that differ in little: one class, a constructor argument
public class PARTNAME : WordChip
{
    public PARTNAME(IMachine machine, string variant = "PARTNAME") : base(machine) { ...; Reset(); }

    [Measures("degC", -55, 150)] public double Temperature { get; set; } = 25;      // unit and the range of the PART
    protected override void PowerOn() { ... }   // registers are 0 already: set the ones that are not
    protected override void Sample() { ... }    // a conversion is done: latch values, set ready bits, raise Interrupt
}
```

* **Time**: `Single(seconds)` for one conversion, `Continuous(period)` for a series, `StopSampling()`. Values are latched in
  `Sample()`, never when a property is set or a register is read. Use the data sheet's typical time.
* **Power**: a chip that is asleep after power-on measures nothing until it is told to. That is where most stubs are wrong.
* **Ready bits** clear the way the data sheet says (by reading the data, the status, or by writing).
* **Interrupt pin**: `Interrupt` with its real polarity, and `InterruptUsed` true while it is enabled, so samples are on time.
* Read-only registers do not change when written. Reset commands reset. Reserved addresses read what the sheet says or 0.
* Raw values: use `Signed(value, bits)`, `Unsigned(value, bits)`; they limit like the chip does. Use `Little`/`Big` to store.
* For a formula with calibration (Bosch, Sensirion's older parts, Melexis) put plausible constants into the calibration registers
  and find the raw value by solving the sheet's compensation formula, by bisection where it has no inverse.

**Names and units.** `Temperature` degC, `Humidity` %, `Pressure` hPa, `Illuminance` lx, `Distance` mm, `AccelerationX` g,
`AngularRateX` deg/s, `MagneticFieldX` uT, `CO2`/`ECO2` ppm, `TVOC` ppb, `PM25` ug/m3, `Voltage` V, `Angle` deg, `Touched` as a bit mask.
The driver's channel has the same name in snake case: `acceleration_x`. The bench, the board tool and the Lab find them by that.

### 3. The driver

```c
static bool partname_decode(const uint8_t *cal, const uint8_t *d, float *v)
{
    (void)cal;
    v[0] = be16s(d) * 0.0078125f;
    return true;                                /* false: checksum wrong, not ready, overflow */
}

const sensor_chip_tst sensor_partname_st = {
    .name_pc = "PARTNAME", .address_u8 = 0x48, .power_up_ms_u16 = 2,
    .job_ast = {
        [SENSOR_IDENTIFY]  = SENSOR_STEPS(SENSOR_ID(0x75, 0x0F)),           /* value, register */
        [SENSOR_CONFIGURE] = SENSOR_STEPS(SENSOR_WRITE(0x01, 0x80, 0x00)),
        [SENSOR_MEASURE]   = SENSOR_STEPS(SENSOR_WRITE_WAIT(16, 0x01, 0x01), SENSOR_READ(2, 0x00)),
        [SENSOR_SLEEP]     = SENSOR_STEPS(SENSOR_WRITE(0x01, 0x00)),
    },
    .data_size_u16 = 2, SENSOR_CHANNELS({"temperature", "degC"}), .decode = partname_decode,
};
```

Steps (`sensor.h`): `SENSOR_WRITE(bytes)`, `SENSOR_WRITE_WAIT(ms, bytes)`, `SENSOR_READ(n, bytes)` (write, repeated start, read into
the data), `SENSOR_READ_ONLY(n)`, `SENSOR_READ_CAL(n, bytes)` (kept for `decode`), `SENSOR_POLL(ms, mask, value, bytes)`, `SENSOR_ID`,
`SENSOR_ID2`, `SENSOR_PAUSE(ms)`; anything else with the fields by name (`.at_u8` picks the byte that is checked).

* The data sheet's **longest** time goes into a wait (the model uses the typical one), or poll a ready bit.
* The line must read `const sensor_chip_tst sensor_<name>_st = {` at the start of a line: the list of chips is made from it.
* One chip, one instance; sister parts share the decoder. Numbers through `sensor_math.h`, no C library.
* At most `SENSOR_MAX_VALUES` (16) channels: a camera gives smallest, largest, mean and centre.

### 4. The bench

While you write, nothing has to be built:

```bash
export RENODE_BIN=.../renode TMPDIR=<a folder with room>
embeddyn mechatronics sensor try WORK          # the same as the line below, with the work folder's files in the right order
python -m embeddyn.mechatronics.sensor_bench --renode <renode sources> --with mychips.c --with MyChips.cs --with cases.py
```

Renode's sources are found from `EMBEDDYN_RENODE_TREE`, else from `RENODE_BIN`'s tree; `--renode` names them.

It prints what was set and what the firmware read, for two settings each. A case is needed only when the defaults do not fit:
`CASES = {"partname": Case(tolerance={"pressure": 0.5}, values={"distance": (120, 900)}, names={"lux": "illuminance"})}`.
A tolerance is the resolution of the part in the mode that is set, with the reason beside it. Never widen one to make a chip pass.

* `--with` files are compiled one at a time in the order given: a `.cs` with a base class (`SizedRegisterChip`, `WideRegisterChip`,
  `StMotion`) comes before the models that derive from it. Helper `.cs` files that are already in the tree need no `--with`.
* A `Measures` property of type `int` needs whole numbers in `Case.values`; the bench's own choice is a fraction and fails with
  "Could not convert FloatToken to Int32". Prefer `double` for anything measured.
* A driver name and a model name match without case and without `_` (`lidarlite_v3` finds `LIDARLITE_V3`); a driver for a chip
  that the model serves under another name needs `Case(chip="LPS22HB")`.
* The bench can only follow constant steps of up to 255 bytes. A chip that wants a read value written back (factory trim bits,
  the stop variable of the VL53L0X) or a firmware upload (VL53L5CX) gets a driver that assumes the reset values, says so in a
  comment, and a model case (`_PRELOADED`) that starts where the maker's start-up code leaves it.

When it passes and no mark is left, `embeddyn mechatronics sensor add WORK` puts the files in place. By hand that is: model into
Renode's tree, driver into `src/chips/`, the case into `embeddyn/mechatronics/sensor_cases.py`, then
`python externals/chsm/languages/c/modules/devices/sensor/list_chips.py` (the list in `sensor_chips.h`) and
`python -m embeddyn.mechatronics.boardkit.sensors <renode sources>` (`boardkit/sensors.json`: the board tool offers it).
Either way, then build Renode and run every chip once more:

```bash
make -C examples/mechatronics/sensors && python -m embeddyn.mechatronics.sensor_bench -q
```

A file that should hold the new class beside its sisters (`TiTemperature.cs`, `ti_temperature.c`) is moved there by hand after
`add`; run `list_chips.py` and the bench again.

### 5. Check once more, against the source

Read your model and driver again with the source open and look for what the bench cannot see: identity address, reset values,
ranges, the bits a driver of someone else would use that you skipped. If a maker's or Arduino driver is at hand, follow its
`begin()` and `read()` by hand through your model: every byte it checks has to come out right.

## Not an I2C or SPI chip

| Output | Use |
|---|---|
| analog voltage | a row in `boardkit/analog_sensors.json` (transfer function), kind `analog_chip` |
| pulses, switch contacts | the kinds `flow`, `switch`, `pir`, `sonar` |
| 1-Wire | derive from `Parts/DS18B20.cs` |
| serial frames | `Parts/PinUART.cs` or an `IUART` model |

## Pitfalls

* A stub that answers "some" values passes a casual look. The identity at the wrong address (found here: LIS3MDL at 0x00 instead
  of 0x0F) makes every real driver give up.
* ST: address increment is bit 7 of the sub-address on older parts, a control bit on newer ones. Bosch: SPI reads have a dummy byte
  on BMP3/BMP5/BMI parts and none on BMx280.
* A chip that does not acknowledge cannot be modelled; reads give 0xFF and the CRC does not fit. Drivers must wait, not rely on it.
* The firmware runs at 4 MHz and prints 4 digits after the point: use units where that is enough.
* A Renode monitor `Write` to an SPI peripheral does not end with `FinishTransmission`: a script test calls it itself.
* To try a corrected copy of a model that is already built into Renode, give the copy a temporary class name: the same name
  fails with "assembly already loaded". Rename it back when it replaces the original in the tree.
* One driver talks to one I2C address. A chip that answers on two (VEML6070: 0x38 and 0x39) gets a model but no sensor-machine
  driver yet; say so in the model's summary.
* Wire the interrupt pin in the board files too (`Interrupt -> gpio0@19`): a library that polls works without it and hides that it
  is missing.
* In a `.repl` for the STM32L476, `dac` and `rtc` are taken by the platform; name the part `chip` or after the part.
* Never copy text, tables or code from a data sheet or a GPL driver into the repository. Facts (addresses, formulas) are fine.
