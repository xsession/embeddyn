# Radio networks of ESP32, ESP8266 and nRF52840

The emulated chips have radios. Firmware that you build for a real board joins a network, connects over Bluetooth or sends ESP-NOW packets to other
emulated boards, and does not know the difference. A map shows who hears whom.

![Six boards of a mesh on the map, and what one of them knows](../images/lab/radio-topology.png)

| Chip | Wi-Fi | Bluetooth LE |
|---|---|---|
| **ESP32** | access point and station with WPA2, ESP-NOW | advertising, scanning, connections with services |
| **ESP8266** | station with WPA2, ESP-NOW | has none |
| **nRF52840** | has none | advertising and scanning |

LoRa is there too, on the TTGO LoRa32: [LoRa and GPS](lora-gps.md).

They need the Renode that comes with embeddyn.

## Your first five minutes

1. **Open ▾ › Complete projects › mixed-mesh.yaml**, then **Run**.
2. Look at **The air**. A blue line is Wi-Fi, an orange one Bluetooth. The number on it is the strength; choose **delivery** for how much comes through.
3. Drag a board away. Its lines get thinner and end.
4. Click **esp32_4** and press **Radio off**. **What node 1 knows** shows after six seconds that it is silent, and which way packets take now.

## The four projects

| Project | What it is |
|---|---|
| `wifi-ble-demo` | an ESP32 as access point and Bluetooth peripheral, an ESP32 and an ESP8266 that join it |
| `ble-range-test` | two nRF52840 SuperMini count packets while you pull the distance |
| `mixed-mesh` | two ESP32, two ESP8266 and two nRF52840 pass readings on, over both kinds of radio |
| `wireless-bridge` | two ESP32 replace a serial cable between a computer and a Modbus drive |

Each has a README with the source of its firmware, how to build it, and what to do with real boards.

## The instrument

**+ Add component… › Library › Radio topology.** Wire the signal of the air to **A**. Wire the console of a mesh node to **B** if you have one.

| | |
|---|---|
| **what the air carries** | every packet that was sent and heard in the last 8 seconds, from the emulation |
| **what the node knows** | the mesh as the node on B reports it. This works with a real board on a serial port, too |
| **strength**, **delivery** | what is written on each line |
| **Radio off** | switches off the radios of the board you clicked |

Point at a line for both directions. Click a board for all that it hears.

## Your own network

The boards of one network are in one Renode script. Copy `network/mesh.resc` of the project and change it:

```text
$quantum="0.0001"
include $air_scripts/radio-air.resc

$board="kitchen"; $image=$ORIGIN/../firmware/kitchen.bin; $symbols=$ORIGIN/../firmware/kitchen.elf; $id="01"
include $air_scripts/radio-esp32.resc
$board="garden"; $image=$ORIGIN/../firmware/garden.elf; $id="02"
include $air_scripts/radio-nrf52840.resc

air Place "kitchen" 0 0
air Place "garden" 20 5
air Walls "kitchen" "garden" 10
```

- An ESP32 needs the whole flash as `$image` and its ELF as `$symbols`; an ESP8266 the whole flash; an nRF52840 its ELF.
- `air Exponent 2` is free space, 2.4 the start value, 3.3 a house. `air Fading`, `air ExtraLoss`, `air Off` and `air On` do what they say.
- The Lab shows the serial ports of one board. A `FarConsole` brings another board's console there: see the end of `mesh.resc`.

## How far to trust it

The firmware is the real one, with the makers' own Wi-Fi and Bluetooth libraries. The radio waves are a simple rule: strength falls with distance, varies a little,
and a packet near the limit gets lost, as does one that another drowns. **Use it to find faults in programs and protocols, not to plan where boards go.**

Not emulated: Bluetooth pairing and encryption, Bluetooth Classic, the 2 Mbit/s and long-range modes on the ESP32, Wi-Fi with 40 MHz on the air (its strength and speed are those of
20 MHz), what a radio takes from the battery. **None of the four projects has run on real boards yet.**
