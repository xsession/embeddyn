# Wireless bridge: RS-232 to RS-485 (Modbus RTU)

Two ESP32 in place of a serial cable. One is on the computer's RS-232 port, the other on an RS-485 bus. What comes in at one end goes out
at the other. The computer's Modbus program does not know that there is no cable.

    computer ── RS-232 ── MAX3232 ── ESP32  ))) ESP-NOW (((  ESP32 ── MAX3485 ── RS-485 ── Modbus devices

Both boards run the same firmware. A jumper says which end a board is.

## Try it in the Lab

**Open ▾ › Complete projects › wireless-bridge.yaml**, then **Run**. After 1.5 seconds of machine time both LINK lights are on and the
computer reads the drive five times a second. Two emulated ESP32 are slow: a second of theirs takes the computer about ten.

- **Temperature at the drive** is what the computer reads. **Set-point from the computer** goes to the drive.
- **Distance between the boards** and **Radio packets lost by disturbance** make the air bad. The bridge repeats lost packets: with 30 % lost, all 18 requests
  of a trial were still answered, after some 70 ms instead of 20.
- Type `status` in a console, or press a board's RESET.

Both boards run the same firmware as real ones, with Espressif's own ESP-NOW, on an [emulated radio](../../../../docs/lab/radio.md).
**It was not tried on two real boards yet.**

## Wiring

| ESP32 pin | Computer end: MAX3232 module | Field end: MAX3485 module |
|---|---|---|
| GPIO16 | R1OUT | RO |
| GPIO17 | T1IN | DI |
| GPIO4 | not connected | DE and /RE together, with 10 kΩ to GND |
| GPIO13 | not connected | GND: this is the ROLE jumper |
| GPIO2 | LED: the other board is heard | the same |
| GPIO18 | LED with 330 Ω: a frame passes | the same |
| 3V3, GND | VCC, GND | VCC, GND |

- **Computer end:** T1OUT to pin 2 of a DB9 socket, R1IN to pin 3, GND to pin 5. A USB to RS-232 adapter works as well.
- **Field end:** A and B to the bus, and its GND to the devices' GND. A 120 Ω resistor between A and B belongs at each end of the bus only.
- **Take the 3.3 V types.** A MAX232 or MAX485 at 5 V damages the ESP32's input.
- The 10 kΩ resistor keeps the bus free while the ESP32 starts.
- These pins are for an ESP32-WROOM. On a WROVER, 16 and 17 are taken: choose others in `config.h`.

An ESP8266 has only one full serial port, which its console and its flashing need too. That is why this is an ESP32.

## Build and flash

1. Set your own `kNetworkKey` in [config.h](firmware/wireless_bridge/config.h).
2. Build with arduino-cli and the Arduino ESP32 core (tried with 4.0.0), and flash both boards:

```bash
./firmware/build.sh
```

```bash
arduino-cli upload -b esp32:esp32:esp32 -p /dev/ttyUSB0 --input-dir firmware/build firmware/wireless_bridge
```

`build.sh` makes the Lab's `wireless-bridge.bin` and `.elf` as well: it is the same program.

## Settings

The console is on USB, 115200 baud:

| Command | What it does |
|---|---|
| `status` | which end it is, whether the other is heard, frames sent and received, packets repeated. *Lost* are frames that nobody acknowledged; some of them did arrive |
| `port 9600 8N1` | sets this board's wired port and keeps it. Formats: 8N1 8E1 8O1 8N2 7E1 7O1 |

At first the computer's end has 115200 8N1 and the field end 19200 8E1. The two ends need not be equal: the computer's port is better fast.

**In the Modbus program set the time-out to 300 ms or more.** The radio adds some milliseconds, more when it has to repeat.

## What it does with a frame

- A Modbus RTU frame goes on as soon as its checksum is right. Other data goes on after a pause of about 10 ms, up to 1024 bytes at once.
- Every radio packet is acknowledged, and repeated five times if not. A frame comes out once, whole and in order, or not at all.
- What could not be sent within half a second is dropped: an old command to a machine does harm.
- For the devices on the bus the computer is the only master. Do not put a second one there.

## Safety

- Packets carry a tag made with your key, so strangers cannot simply write to your bus. They are **not encrypted**, and somebody who
  records packets can play them again later. Do not use it for anything where a wrong command hurts somebody.
- Never use a radio link for an emergency stop.
