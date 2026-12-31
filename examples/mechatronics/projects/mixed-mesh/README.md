# A mesh of ESP32, ESP8266 and nRF52840

Six boards pass each other's readings on. No router, no master, and no single radio that they all have:

| Boards | Radio |
|---|---|
| 1 and 4: ESP32 | ESP-NOW and Bluetooth LE |
| 2 and 6: ESP8266 | ESP-NOW (Wi-Fi) only |
| 3 and 5: nRF52840 SuperMini | Bluetooth LE only |

An ESP8266 and an nRF52840 cannot hear each other. An ESP32 hears both, and repeats on each radio what came on the other.

## In the Lab

**Open ▾ › Complete projects › mixed-mesh.yaml**, then **Run**. Six chips at once are slow: a second of theirs takes the computer six to fifteen.

- **The air** shows every link that is really there: how strong, and how much comes through. **Drag a board** to another place while it runs.
- **What node 1 knows** is drawn from what the firmware of node 1 reports: who is alive, over whom, how many hops, what each one hears.
- Click **esp32_4** and press **Radio off**. After six seconds the others call it silent, and packets that came over it take another way.
  Switch off **esp32_1** as well: now nothing joins the two kinds of radio.
- Pull a **Temperature**, and read it at the other end of the mesh.

A console line reads like this:

    node 5 nRF52840 15.00 C, 2 hops over 4, 8 of 9 came, hears 1 (-90 dBm) 4 (-76 dBm) 3 (-89 dBm)

## How it works

All of it is in [mesh.h](firmware/mesh.h), the same file for the three chips.

- Every second a node sends its reading, a running number, and whom it hears.
- Who gets a packet for the first time sends it on after a short random wait, five times at most in its life. Copies are dropped.
- Nobody computes a route. That is why a dead board does no harm as long as another way exists.
- For some ten boards it is good. With many more, the repeats fill the air.

There is **no encryption and no check of the sender**: everybody near can read and invent packets. Do not switch anything with it that matters.

## Real boards

It was not tried on real boards yet.

| Chip | Program | Sensor | Console |
|---|---|---|---|
| ESP32 | `esp32_node` | GPIO34, 0 to 3.3 V | USB, 115200. GPIO13 to GND: report every two seconds |
| ESP8266 | `esp8266_node` | A0, **0 to 1 V** at the bare chip | USB, 115200 |
| nRF52840 | `nrf52840_node` | P0.02, 0 to 3.3 V | P0.06, 115200 |

0.1 V is one degree, and 0 V is 15 °C. The number of a node is the last byte of its chip address: two boards with the same one need other numbers.
All ESP-NOW boards are on Wi-Fi channel 6.

## Build

- ESP32: `./firmware/build.sh` with arduino-cli and the Arduino ESP32 core (tried with 4.0.0)
- nRF52840: `ZEPHYR_BASE=<zephyr> ./firmware/build_nrf52840.sh`
- ESP8266: `IDF_PATH=<sdk> ./firmware/build_esp8266.sh` with ESP8266_RTOS_SDK 3.4

`esp8266_node.bin` is the whole flash: `python -m esptool --chip esp8266 write_flash 0x0 esp8266_node.bin`. `nrf52840_node.uf2` goes to the USB drive that a SuperMini
shows after RST was connected to GND twice, quickly. For boards at another computer see `docs/lab/stations.md`.
