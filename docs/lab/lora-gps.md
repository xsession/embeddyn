# LoRa and GPS: TTGO LoRa32 and NEO-6M

The Lab has the **TTGO LoRa32 for 433/470 MHz** (ESP32, SX1278, OLED) and the **NEO-6M-0-001** GPS module. Your sketch runs on them unchanged.

## Try both

1. **Open ▾ › Complete projects › lora-gps-tracker.yaml**, then **Run**.
2. Drag the tracker on the map. Its GPS reads the new place, and the base shows the new distance.
3. Set **Satellites the GPS sees** to 0, or pull the tracker some kilometres away.

![The tracker on the map, both displays and what the base says](../images/lab/lora-gps.png)

[Wires, programs and what to change for real boards](https://github.com/xsession/embeddyn/tree/main/examples/mechatronics/projects/lora-gps-tracker).

## The board

**＋ Add component… › Library**, then search for `LoRa32`. Look at the label of your board:

| In the Lab | On the board | OLED | LoRa reset | LED |
|---|---|---|---|---|
| TTGO LoRa32 **V2.1** | T3 V1.6 | GPIO21, 22 | GPIO23 | GPIO25 |
| TTGO LoRa32 **V2.0** | T3 V1.3 or V2 | GPIO21, 22 | GPIO12 | not shown, it hangs on the OLED's wire |
| TTGO LoRa32 **V1** | V1 | GPIO4, 15 | GPIO14 | GPIO2 |

The LoRa chip is on GPIO5 (SCK), 19 (MISO), 27 (MOSI), 18 (CS) and 26 (DIO0) on all three. Each board starts with a demo; choose your own program as the
merged flash image (`<sketch>.ino.merged.bin` from arduino-cli).

## The GPS module

On your own board ([how](../guides/your-own-board.md)), add a part of kind `gnss`:

```yaml
parts:
  - {id: gps, kind: gnss, model: NEO-6M, pins: {bus: uart1, pps: GPIO39}}
```

The Lab then has sliders for latitude, longitude, height, speed and the number of satellites. The module sends the usual NMEA sentences at 9600 baud, answers
u-blox messages (version, rate, baud rate, sentences on and off, position, time), and gives a pulse every second while it has a fix.

## Your own LoRa network

As in [Radio networks](radio.md#your-own-network), with one more line at the start and another script for the board:

```text
include $air_scripts/radio-air.resc
include $air_scripts/LoraAir.cs

$board="gate"; $image=$ORIGIN/../firmware/gate.bin; $symbols=$ORIGIN/../firmware/gate.elf; $id="01"
include $air_scripts/radio-ttgo-lora32.resc
air Place "gate" 0 0
```

`air FollowGps sysbus.gps "gate"` makes a GPS read the place of its board, and `air Origin 47.4979 19.0402 110` says where on earth the middle of the map is.

## How far to trust it

- **Taken from the program:** frequency, power, spreading factor, bandwidth and time on the air. A receiver with other settings hears nothing.
- **Simple rules:** strength falls with distance, and a packet comes through when it is above what its spreading factor needs. Two packets at the same time
  disturb each other. Hills, houses and antennas are not in it: **the distance you reach outside will be another one.**
- **Not emulated:** the older FSK mode of the chip, the card slot, the battery, the GPS's own I2C port, and errors of the GPS position.
