# BLE range test: two nRF52840 SuperMini

How far does Bluetooth reach? One board sends ten numbered packets a second. The other counts what comes, and measures how strong it is.

## In the Lab

**Open ▾ › Complete projects › ble-range-test.yaml**, then **Run**. Pull **Distance between the boards**. The receiver writes a line every second:

    range: 10 of 10, -65 dBm (weakest -69), 0 % lost in 5 s

This is what came out, 9 seconds at each distance:

| Distance | Strength | Lost |
|---|---|---|
| 5 m | −57 dBm | 0 % |
| 20 m | −72 dBm | 1 % |
| 60 m | −82 dBm | 0 % |
| 100 m | −88 dBm | 0 % |
| 130 m | −90 dBm | 6 % |
| 160 m | −92 dBm | 14 % |
| 200 m | −94 dBm | 48 % |
| 250 m | −95 dBm | 84 % |

**Packets lost by disturbance** adds loss that has nothing to do with the distance, such as a busy Wi-Fi next door.

These distances follow from a simple rule: a transmitter of 0 dBm, a receiver that needs −95 dBm, and a loss that grows with 24 dB for ten times the
distance, plus some fading. Buildings and the ground are only in that one number. A wall costs 5 to 15 dB, a hand
round the board 10 dB or more. **Measure your own place with real boards.**

Change the rule at the end of [network/range.resc](network/range.resc): `air Exponent 2` is free space, `air Exponent 3.3` a house, `air Walls "beacon" "receiver" 12` a wall of 12 dB.

## With two real boards

This was not tried on real boards yet. The firmware uses nothing that is only in the emulation.

1. Put `range_beacon` on one board and `range_receiver` on the other:
    - **Over USB:** connect RST to GND twice, quickly. Copy `firmware/range_beacon.uf2` to the drive that appears. It is for boards whose `INFO_UF2.TXT` names
      SoftDevice S140 6.1.1.
    - **With a debug probe** (J-Link, ST-Link) on the SWD pads: `firmware/range_beacon.elf`. **This replaces the board's USB bootloader.** Save it first if you want it back.
    - A board at another computer: see *Hardware at another computer* in the documentation (`docs/lab/stations.md`).
2. Read the receiver at pin P0.06 (marked 006) with a USB serial adapter for 3.3 V, 115200 baud.
3. Leave the beacon and walk away with the receiver. Its blue LED is on while less than 10 % is lost, blinks up to 50 %, and is off beyond.

Every packet is sent on three channels one after the other, and the receiver listens to one of them. A single line with 9 of 10 between good ones is a
packet that came just after the second was over.

## Build

`ZEPHYR_BASE=<zephyr> ./firmware/build.sh`
