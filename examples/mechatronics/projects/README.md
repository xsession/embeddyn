# Complete projects

The ready machines of embeddyn Lab, each saved as a project with its firmware, jobs, parts and CAD. More about them is in the documentation (`docs/machines`).

In the Lab: **Open** > **Complete projects**. From a file: the `.yaml` with the folder's name.

### Machines that make something

| Folder | What happens | Firmware |
|---|---|---|
| `3d-printer` | A Voron V0.2 homes, warms up and prints a tag with a star (about 65 s of machine time) | Klipper, STM32F407 |
| `3d-printer-bad-spool` | The same printer with damp filament that has bubbles and a thick place: gaps in the print, then it gets stuck and Klipper pauses (about 60 s) | Klipper, STM32F407 |
| `laser-cutter` | An OLSK Small Laser engraves a rosette and cuts out a coaster (about 18 s) | grblHAL, STM32F446 |
| `small-cnc` | An OLSK Small CNC mills a plate with a pocket and holes | grblHAL, STM32F446 |
| `mill-3-axis` | Mills a valve body from a block, in 7 clampings (about 165 s) | grblHAL, STM32F446 |
| `mill-4-axis` | The same part in 2 clampings (about 159 s) | grblHAL, STM32F446 |
| `mill-5-axis` | The same part in 1 clamping (about 153 s) | grblHAL, STM32F446 |
| `mill-5-axis`, file `mill-5-axis-aluminium.yaml` | The same part in aluminium, with coolant and feeds fitted to it (about 340 s) | grblHAL, STM32F446 |
| `production-hall`, file `job-shop.hall.yaml` | A hall of 44 machines makes three products in about 8 days: run `embeddyn mechatronics hall job-shop.hall.yaml`, or press **Example** in the Lab's **Hall** tab | none |

The mills also show heat (button **Heat** in the 3-D view), coolant and flying chips. To fit a job to another material, click the machine and press
**Optimize the job...**.

### Gears, ropes and forces

Work them with their sliders. The **Forces** button in the 3-D view shows what each part bears.

| Folder | Sliders |
|---|---|
| `winch-crane` | lift or lower the load, swing the jib |
| `excavator-arm` | boom, stick, bucket |
| `differential` | speed of the engine, a brake on either wheel |
| `front-axle` | steering wheel, a push on the chassis |

### Robots and others

| Folder | What happens | Firmware |
|---|---|---|
| `robot-cat` | A cat of 13 servos finds the red ball with the camera in its head and follows it | STM32H747 |
| `robot-cat-with-cables` | The cat on hobby servos; its cables age as it walks | none |
| `robot-cat-trotting` | The simple cat: trots and holds a heading | none |
| `humanoid-robot` | Stands, squats, waves. It does not walk | none |
| `ct-scanner` | A helical scan, and a worn X-ray tube that a monitor tells from a good one | none |
| `spect-scanner` | A SPECT camera from the firmware to the image: it finds its centre of rotation with a point source; it follows the body of a drawn patient and shows the heart. [More](spect-scanner/README.md) | 1 or 2 x STM32L476 |
| `patient-table` | A scanner's table lifts a patient and goes through the planes of CT, PET and SPECT; switches break its brakes and its coupling (3 to 5 minutes) | two STM32L476 |
| `ct-scan` | A CT scanner turns, moves the table and takes an image of a chest; switches break the encoder, the tube or a detector channel (3 minutes to the image) | four STM32L476 and Verilog |
| `ct-scan/ct-phantom.yaml` | The same CT with a detector of 30 X-Tile HS modules takes the accreditation phantom, and a card holds each value against its limit and a real scanner | four STM32L476 and Verilog |
| `spect-ct` | One table takes a chest through a CT and two gamma cameras; the CT corrects the absorption, and both images are laid over each other. A second project aligns the scanners with three capsules (10 to 15 minutes). [More](spect-ct/README.md) | six STM32L476 and Verilog |
| `pet-scan` | A ring of 24 detector modules counts the photon pairs of a chest with a nodule; Verilog finds the pairs, a CT corrects them. A second project has the six balls of the NEMA test. [More](pet-scan/README.md) | three STM32L476 and Verilog |
| `whole-scanner` | One table takes a chest through a CT, a PET and two gamma cameras; one machine log gives three images in one frame, for the scan viewer and as DICOM files. A second project aligns the planes with three capsules. [More](whole-scanner/README.md) | seven STM32L476 and Verilog |
| `haptic-panel` | Raises keys, waves and letters under a finger | STM32F405 |
| `robot-arm-with-firmware` | Three joints; shoulder and elbow each have their own controller | 2 x STM32L476 |
| `joint-with-firmware` | One such joint turns an arm to the angle of a slider | STM32L476 |
| `joint-as-a-model` | The same with the controller as a formula: much faster | none |
| `cryostat-with-firmware` | A 4 K cryostat pumps itself, cools down, holds a sample at 10 K and warms up again; open a leak or let its cooling water get warm. [More](cryostat-with-firmware/README.md) | STM32L476 |
| [`../laptop-cooling`](../laptop-cooling) | Two blowers, heat pipes and fins of a 15-inch gaming laptop under a changing load; the firmware keeps the processors cool with as little noise as it can | STM32L476 |
| `boards-on-a-serial-line` | Two boards send each other bytes; see the two serial monitors | 2 x STM32F405 |
| `touch-menu` | A menu on the OLED of a LilyGO T-Beam, worked with four pads of an MPR121 touch chip. Tick **real-time ×** first; the four push buttons are the pads. [Lecture](../firmware/tbeam-menu-zephyr/README.md) | Zephyr and LVGL, ESP32 |
| `wireless-bridge` | Two ESP32 in place of a serial cable: a computer on RS-232 reads and sets a Modbus drive on RS-485. [Wiring and firmware](wireless-bridge/README.md) | Arduino, 2 x ESP32 |
| `wifi-ble-demo` | An ESP32 opens a Wi-Fi network and a Bluetooth service; another ESP32 and an ESP8266 join. [More](wifi-ble-demo/README.md) | Arduino and ESP8266 SDK |
| `ble-range-test` | Two nRF52840 SuperMini count Bluetooth packets while you pull the distance. [More](ble-range-test/README.md) | Zephyr, 2 x nRF52840 |
| `mixed-mesh` | Six boards pass readings on, over ESP-NOW and Bluetooth; switch one off and the others find another way. [More](mixed-mesh/README.md) | 2 x ESP32, 2 x ESP8266, 2 x nRF52840 |
| `lora-gps-tracker` | A TTGO LoRa32 with a NEO-6M GPS sends where it is over LoRa; another one shows the distance. Drag the tracker over the map. [More](lora-gps-tracker/README.md) | Arduino, 2 x ESP32 with SX1278 |
| `gsm-modems` | A car with a BG96 reports its position and opens a gate by text message; the gate has a SIM900 and answers. [More](gsm-modems/README.md) | Arduino, 2 x ESP32 |
| `power-unit` | Battery and drive electronics under a load set by a slider | none |

## Run one

In the Lab: **Open** > **Complete projects**, choose one, then **3-D view** and **Run**.
The project runs until you press Stop.

The printer, the laser and the mills start their job by themselves. The mills need about 5 to 10 s of computer time for each second of the machine. In the cat video, the ball was moved by hand while the cat walked:

| Machine time | Slider | From | To |
|---|---|---|---|
| 8 s | `ball_side` | 348 | -498 |
| 15 s | `ball_far` | 1598.8 | 2698.8 |

At the end of the laser video, the `window` slider was moved to open the window.

## What is in a project folder

Only what the machine needs is there: one without firmware has no `firmware/`, one without foreign CAD no `models/`.

| Folder | What it has |
|---|---|
| `firmware/` | the program of the emulated chip, ready built; `<program>/` is its source, `build.sh` builds it again |
| `jobs/` | the G-code of the print, the cut or the milling |
| `parts/` | mechanics, cables, wiring and heat of the machine |
| `models/` | the CAD that the 3-D view draws, with its licence and source |
| `renode/`, `emulations/` | the emulated board; for the printer also Klipper's `klipper-f407.cfg` |

## Build the firmware again

`firmware/build.sh` in a project builds its program from the source beside it, and the head of the script says what it needs. For the STM32 it is an
Arm compiler: `./firmware/build.sh CROSS=/path/to/bin/arm-none-eabi-`. In the Lab, click the firmware part with the right button and choose **Edit the source in VS Code**.

- Klipper and grblHAL are here with the files that these programs need; `SOURCE.txt` names the repository and the commit.
- The programs were built again from these folders and compared. The STM32 and nRF52840 ones have the same bytes, apart from a path in grblHAL's text and from
  the time and the computer's name in Klipper's version.
- Several projects share a program. The sources in `../firmware`, `../haptics` and `../milling` are the originals: change those, then run
  `python copy_sources.py` here. `python copy_sources.py --check` only tells what differs.

## Change a machine

To open a machine's own editor with **Change...** (mechanics, cables, heat), copy its parts into
your parts library once, from embeddyn's folder, then reload the Lab's page:

```bash
mkdir -p ~/.local/share/embeddyn/parts && cp examples/mechatronics/projects/*/parts/*.* ~/.local/share/embeddyn/parts/
```

## What stays outside

- The files in `renode/` find embeddyn by a relative path. If you copy a project to another place, change `$ORIGIN/../../../../..` there
  to embeddyn's folder.
- The printer also needs Klipper's host program, which is not in embeddyn: `git clone https://github.com/Klipper3d/klipper`,
  then set `EMBEDDYN_KLIPPER` to its folder.

## Licences

The printer's CAD (Voron, GPL-3.0) and the CAD of the laser and the small CNC (OLSK, CERN-OHL-W-2.0) belong to their makers; see `models/`.
Klipper and grblHAL are GPL-3.0. Keep this in mind before you pass the folders on.
