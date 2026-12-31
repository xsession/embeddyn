# Servo drive: a dual-core microcontroller and an FPGA from its bitstream

Two axes, one CAN bus. Everything is here in source, and what runs is what a board would be programmed with: an ELF for the
Cortex-M3, a TI `.out` for the C28x and a `.bit` (or `.mcs`) for the FPGA.

| Part | Runs | Source |
|---|---|---|
| F28M35H52C1, Cortex-M3 | CANopen node 2, CiA 402 states, SPI with DMA | `firmware/m3` |
| F28M35H52C1, C28x | profile, position and speed control, 20 kHz | `firmware/c28` |
| XC7A35T | two encoders, two H-bridges with dead time, SPI slave with CRC-16, watchdogs, latched faults, trace memory | `hdl` |
| Two motors with encoders | a model (time constant 10 ms, 1 µm a count) | `board/ServoAxis.cs` |

The transfer between processor and FPGA is described at the top of `hdl/servo_core.v`, the shared memory of the two cores in
`firmware/shared.h`.

## Run it

Needs embeddyn with its Renode build, Verilator and Yosys (OSS CAD Suite), and `XRAY_DB` for the bitstream. Firmware and
bitstream are built already.

```bash
make model model-rtl     # the FPGA as a compiled model: from image/servo_io.bit, and from the HDL
make check               # both compared pin by pin; then the drive with each: CAN, motion, emergency stop
python board/run.py --trace pins.vcd      # all FPGA pins for GTKWave
```

In the Lab, open `servo-drive.yaml`. It builds the FPGA itself from `fpga.json`: from the HDL, or with `"model": "image"` there from
the bitstream. *FPGA debug* holds the design at any of its clocks and shows its signals, while both processors and the motors wait.
*Target* is the position of axis 1 in millimetres; axis 2 follows at half way. Open the emergency stop, close it again, and the drive stays off until *Fault reset*. *FPGA clock speed* is 0.02 there, because
20,000 control periods a second are more than a PC can follow live.

## Change it

| To rebuild | Command | Needs |
|---|---|---|
| Firmware | `make GCC_ARM=…/arm-none-eabi- C2000_CGT=…/ti-cgt-c2000` | Arm GCC, TI C2000 compiler |
| Bitstream | `make bitstream` | openXC7 (`OPENXC7`), `XRAY_DB`, Yosys |
| Testbench of the HDL | `make sim` | Icarus Verilog |
| The FPGA through its flash | `make model-mcs` | openFPGALoader |
| Schematic | `python board/make_schematic.py` | |

## CANopen

| Object | | |
|---|---|---|
| `6040`, `6041` | control word, status word | send `000F` a few times to enable |
| `607A`, `6064` | target, position of axis 1 | µm |
| `6081`, `6083` | profile speed, acceleration | µm/s, µm/s² |
| `2100` | way of axis 2 in thousandths of axis 1 | 500 |
| `2101`, `2102`, `2104`, `2105` | transfers, wrong checksums, overruns, late answers of the C28x | |
| `2110`–`2112` | the FPGA's trace memory: run, address, entry | |

RPDO1 (`202`): target (32 bits), control word. TPDO1 (`182`, on SYNC): status word, position. Emergency: `9000` emergency stop, `8100` link,
`6010` watchdog, `8611` following error.

## Good to know

- `hdl/bridge_pwm.v` multiplies by 1000 with shifts: as a product, Yosys 0.71 loses its sign. The comparison of image and HDL found that. The
  story is in the FPGA emulator's documentation, *When the image and the HDL differ*.
- The constraints fit a Digilent Arty A7-35T. The design was never loaded into one, and there is no power stage: this is an example, not a drive
  for a machine.
