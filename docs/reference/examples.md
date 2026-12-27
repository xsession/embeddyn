# Examples catalogue

All examples live in `examples/mechatronics/`. Run any of them with `embeddyn mechatronics run <file>` (add `--mock` to replace real simulators with built-in models) or open them in the Lab.

## Projects

| Project | Domains and backends | Needs | Shown in |
|---|---|---|---|
| `dc-motor.yaml` | firmware, electrical, mechanical: all mock | — | [Tutorial 1](../tutorials/dc-motor.md), [10](../tutorials/verification.md) |
| `dc-motor-ngspice.yaml` | mock firmware · **ngspice** 20 kHz H-bridge · mock mechanics | libngspice | [Tutorial 2](../tutorials/ngspice.md) |
| `dc-motor-mosfet.yaml` | mock firmware · **ngspice** MOSFET H-bridge with dead time and device losses · mock mechanics | libngspice | [ngspice adapter](ngspice.md#example-mosfet-h-bridge-with-dead-time) |
| `dc-motor-renode.yaml` | **Renode** STM32 speed controller · mock electrical/mechanical | Renode | |
| `dc-motor-full.yaml` | **Renode** firmware · **ngspice** H-bridge · mock mechanics | Renode, libngspice | [Tutorial 2](../tutorials/ngspice.md#step-5-with-real-firmware-too) |
| `servo-drivetrain.yaml` | PI · DCMotorRL · **GearedDrivetrain** with backlash · **ThermalRC** | — | [Tutorials 7](../tutorials/tuning.md), [8](../tutorials/tolerance.md) |
| `mujoco-arm.yaml` | function generator · PI · DCMotorRL · **MuJoCo** arm | `mujoco` | [Tutorial 3](../tutorials/mujoco-arm.md) |
| `rc-servo-lab.yaml` | function generator · pulse generator · **RCServo** · slider; Lab layout | — | [Tutorial 11](../tutorials/lab.md) |
| `rc-servo-l476.yaml` | **Renode** STM32L476 · RCServo · replayed operator; UART console | Renode | [Tutorial 4](../tutorials/rc-servo-firmware.md) |
| `rc-servo-l476-can.yaml` | as above with **CAN** status/command frames | Renode ≥ 1.17 | [Renode adapter](renode.md#can-renode-117) |
| `neopixel-ring-uno.yaml` | **Renode** Arduino Uno (AVR) playing a show exported from the LEDs workspace on a WS2812 ring; `frame` display binding to the ring part | Renode | [LEDs workspace](lab.md#leds-workspace) |
| `rc-servo-l476-canbus.yaml` | **Renode** STM32L476 on a shared **CAN bus** model with a restbus node; 15 m cable | Renode ≥ 1.17 | [Renode CAN](renode.md#can-renode-117) |
| `mujoco-arm-firmware.yaml` | **Renode** STM32L476 · H-bridge · DCMotorRL · ThermalRC · **MuJoCo**; encoder, **SPI** AS5047P, **I²C** AS6221 | Renode ≥ 1.17, `mujoco` | [Tutorial 5](../tutorials/arm-joint-sensors.md) |
| `ir-curtain-channel.yaml` | strobe (firmware) · obstacle · `IrBeamPath` · **ngspice** IR LED driver, phototransistor and comparator | libngspice | [Lab breadboard view](lab.md#breadboard-view) |
| `multiboard-canopen-ble.yaml` | 4 CANopen boards on a **CAN bus** model · BLE gateway · Wi-Fi bridge and access point | — | [Multi-board buses and analyzer](multiboard-comms.md) |
| `rf-lab.yaml` | NFC reader + NTAG213 · EM4100 · UHF Gen2 inventory · LoRaWAN node + gateway · BLE beacon, sensor, phone · WPA2 AP, station, deauther | `cryptography` for LoRaWAN decryption | [RF lab](multiboard-comms.md#the-rf-lab-nfc-rfid-lora-ble-and-wi-fi) |
| `cable-lab.yaml` | CANopen on 130 m of twisted pair (past the 500 kbit/s limit) · I2C TMP102 over 2 m of shielded cable | — | [Distance, cables and I2C](multiboard-comms.md#distance-cables-and-i2c-commsphysical) |
| `wired-lab.yaml` | GPS → MCU over **UART** (NMEA) · PLC ↔ drive on **RS-485** (Modbus RTU) · MCU ↔ LIS3DH on **SPI** · TMP102 on **I2C** · PLC ↔ remote I/O on **Ethernet** (ARP, TCP, Modbus/TCP, UDP); timed fault bursts on every bus | — | [Wired lab](multiboard-comms.md#the-wired-lab-uart-rs-485-spi-i2c-and-ethernet) |
| `serial-link.yaml` | 2 × **Renode** STM32F405 talking to each other over **UART**, a serial monitor on each | Renode ≥ 1.17, built firmware | [A serial line between boards](multiboard-comms.md#a-serial-line-between-boards-serial) |
| `two-wheel-drive.yaml` | 2 × PI · 2 × DCMotorRL · **FMU** wheel · GearedDrivetrain wheel; multi-rate | built FMU | [Tutorial 6](../tutorials/instances-and-fmus.md) |

## Whole machines

These are made in the Lab or with `embeddyn mechatronics machine new`, not kept as files. See [Machines](../machines/index.md).

| File | What it is |
|---|---|
| `emulations/cat_eye_h747.emulation.yaml`, `firmware/cat-eye-h747/` | the eye of the [robot cat](../machines/robot-cat/index.md): finds a red ball in the picture of a camera |
| `emulations/klipper_f407.emulation.yaml`, `firmware/klipper-f407/`, `renode/klipper-f407.cfg` | Klipper for the [3-D printer](../machines/printer/index.md) |
| `emulations/klipper_f407_spool.emulation.yaml`, `renode/klipper-f407-spool.cfg` | the same with a filament sensor, for a [bad spool](../machines/printer/index.md#print-with-a-bad-spool) |
| `emulations/grblhal_f446.emulation.yaml`, `firmware/grblhal-f446/` | grblHAL for the [laser cutter](../machines/laser-cutter/index.md) |
| `jobs/printer-tag.gcode`, `jobs/laser-coaster.gcode` | what they make |

## Light-curtain bench

| File | Command | Shows |
|---|---|---|
| `light-curtain/spect-curtain.yaml` | `curtain-run` (approach; `--scenario static/rod/orbit`) | SPECT curtain heads on the patient phantom |
| `light-curtain/led-sweep.yaml` | `curtain-sweep` | LED half angle × intensity × algorithm on the rod test |
| `light-curtain/alignment-sweep.yaml` | `curtain-sweep` | LED half angle × mounting error |
| `worlds/spect_light_curtain.wbt` | `webots` | the same bench in 3-D, generated by `curtain-webots` |

See [Light-curtain bench and Webots](light-curtain-bench.md).

## Analysis specs

| Spec | Command | Project |
|---|---|---|
| `tuning/servo-pi.yaml` | `tune` | servo-drivetrain |
| `tuning/pi-mock.yaml` | `tune` | dc-motor (mock) |
| `tuning/two-wheel.yaml` | `tune` | two-wheel-drive |
| `tuning/arm-firmware.yaml` | `tune` (Nelder–Mead) | mujoco-arm-firmware |
| `tuning/arm-firmware-cmaes.yaml` | `tune` (CMA-ES, 4 workers) | mujoco-arm-firmware |
| `tuning/dead-time.yaml` | `tune` (4 workers) | dc-motor-mosfet |
| `tolerance/servo.yaml` | `tolerance` | servo-drivetrain |
| `estimation/dc-motor.yaml` | `estimate` | dc-motor + `bench/dc-motor-step-test.csv` |

## Supporting files

| Directory | Contents |
|---|---|
| `firmware/` | C sources and Makefiles for the STM32L476 examples (`rc-servo-l476`, `arm-joint-l476`, `motor-speed-control`) |
| `renode/` | `.resc` scripts and `.repl` platform descriptions (incl. the SPI/I²C sensor platform) |
| `bindings/` | Renode, ngspice and Webots binding files |
| `circuits/` | SPICE netlists (`motor-hbridge.cir`, `motor-hbridge-mosfet.cir`) |
| `mujoco/` | MJCF models (`arm-joint.xml`) |
| `fmus/` | the rotational-load FMU (FMI 2 and 3) and its build script |
| `golden/` | golden waveforms for verification |
| `rc-servo/` | operator command profile (replay CSV) |
| `controllers/`, `worlds/` | Webots controller bridge and worlds |
| `experiments/`, `hil/`, `digital-twin/` | platform features: sweeps, HIL safety policies, twin evidence |
