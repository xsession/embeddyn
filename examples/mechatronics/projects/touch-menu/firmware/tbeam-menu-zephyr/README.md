# T-Beam menu on Zephyr, LVGL and an MPR121

A menu for the TTGO T-Beam's SSD1306 display (128 x 64), operated with four pads of an MPR121 touch chip.

**[Lecture notes](../../../../firmware/tbeam-menu-zephyr/lecture/lecture.pdf)** (PDF): how it works, how to debug and measure it, with exercises and solutions.

| Pad | Key | `Touched` in Renode |
|---|---|---|
| 1 | Up | 2 |
| 7 | Down | 128 |
| 3 | Back | 8 |
| 4 | Enter | 16 |

- `src/menu.c`: the menu. `src/main.c`: its entries. `src/input_mpr121.c`: the touch driver for Zephyr's input subsystem.
- `pins/tbeam_menu.zpinproj`: the pins, for the pin configurator. It writes `pins/pins.overlay`.
- `app.overlay`: the display, the touch chip and the LED on those pins.

## Run in the Lab

Open `examples/mechatronics/tbeam-menu.yaml`, tick **real-time ×** and press **Run**. The four push buttons under
*Instruments* are the pads. Without real time the run is much faster than a hand, and a short press repeats.

## Build

Zephyr 3.6 (`esp32_devkitc_wroom/esp32/procpu`), with its ESP32 blobs and an Xtensa ESP32 compiler:

```
west build -b esp32_devkitc_wroom/esp32/procpu examples/mechatronics/firmware/tbeam-menu-zephyr
```

`build/zephyr/zephyr.bin` belongs at 0x1000 in the flash. `../tbeam-menu-zephyr.bin` is the whole flash image that the
Lab project `tbeam-menu.yaml` runs: 0x1000 bytes of 0xFF, `zephyr.bin`, and 0xFF up to a multiple of 4096. Put
`zephyr.elf` beside it as `tbeam-menu-zephyr.elf` for the names in the Performance workspace.

## Everything that uses I2C runs on the system work queue

The display and the MPR121 share one bus. Zephyr 3.6's ESP32 driver waits for a free bus before it takes its lock, so two
threads can block each other until one read fails with -16 (-EBUSY). LVGL therefore runs on the work queue that also reads
the touch chip.

It also resets the I2C block between the register number and the data of every register read. With `irq-gpios` the
touch chip is only read when a pad changes. The emulated board has IRQ on GPIO25;
on a real one it needs a wire, without which no key arrives.
