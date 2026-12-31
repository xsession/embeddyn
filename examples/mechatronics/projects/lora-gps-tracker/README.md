# LoRa GPS tracker: two TTGO LoRa32 and a NEO-6M

One board carries a GPS module and sends where it is over LoRa, every three seconds. The other one shows how far away that is and in which direction.

| Board | Program | What it does |
|---|---|---|
| tracker | `firmware/lora_tracker` | reads the NEO-6M, sends 18 bytes, shows position, height and speed |
| base | `firmware/lora_base` | listens; shows distance, direction, strength and how many reports are missing |

## In the Lab

**Open ▾ › Complete projects › lora-gps-tracker.yaml**, then **Run**. The first report comes after about two seconds of machine time.

- **Drag the tracker** on the map, or pull the two sliders. Its GPS reads the new place, and the base tells the new distance.
- **Satellites the GPS sees**: 0 is a cellar. The tracker goes on sending, and says that it has no fix.
- Pull it a few kilometres away: first the signal is below the noise (SNR below 0) and still comes through, then reports are missing.
- **RST** starts the tracker again.

## Wires of the tracker

| NEO-6M (NEO-6M-0-001) | TTGO LoRa32 V2.1 |
|---|---|
| VCC | 3V3 |
| GND | GND |
| TX | GPIO34 |
| RX | GPIO4 |
| PPS (if your module has the pin) | GPIO39 |

GPIO34 and 39 can only be inputs, so they are free for this. Keep GPIO12 free: if it is high when the board starts, the board does not start.

## Real boards

**It was not tried on real boards yet.**

1. **Screw the antenna on before you switch a board on.** Sending without one can destroy the radio.
2. Check which version you have. "433/470MHz" ticked on the label means an SX1278: this project. The 868/915 MHz version needs another frequency, and
   in `sx127x.h` another mode byte (without `0x08`).
3. In `firmware/common/config.h` set the frequency your country allows: 433.05 to 434.79 MHz in most of Europe (10 mW, 10 % of the time),
   470 to 510 MHz in China. The antenna must be made for it.
4. In `firmware/lora_base/lora_base.ino` write where your base stands (`kLatitude`, `kLongitude`).
5. Build with `./firmware/build.sh`, or in the Arduino IDE with the board **TTGO LoRa32-OLED**, revision **V2.1 (1.6.1)**, and the library **U8g2**
   (for the IDE, copy the files of `firmware/common` into the folder of each sketch). For the older boards: `REVISION=TTGO_LoRa32_V2` or `TTGO_LoRa32_V1`;
   on a V1 GPIO4 is the display's, so choose another pin for the GPS's RX.

The reports are not encrypted: everybody near can read where the tracker is.
