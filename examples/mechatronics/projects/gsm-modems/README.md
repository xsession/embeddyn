# Mobile network modems: SIM900 and BG96

A car tells a server where it is and opens a gate by text message. The gate answers.

| Board | Modem | Program | What it does |
|---|---|---|---|
| gate | SIM900 (GSM) | `firmware/gsm_gate` | takes `OPEN` and `CLOSE` as a text message, from one number only, and answers with one |
| car | BG96 (LTE-M, NB-IoT, GSM, GPS) | `firmware/gsm_car` | sends its position over MQTT every five seconds; its button opens and closes the gate |

## In the Lab

**Open ▾ › Complete projects › gsm-modems.yaml**, then **Run**. The car is connected after about 15 seconds of machine time.

- Click **Car: button to the gate**. The lamp of the gate lights, and about two seconds after the message the answer is back at the car.
- Pull **Car: mobile signal** down to -120 dBm: the car can no longer publish. Pull it back up and it connects again.
- **Car: satellites** 0: no position.

The network is emulated. **No text message, no data and no costs leave this computer.**

## Wires, the same on both boards

| Modem | ESP32 |
|---|---|
| TX | GPIO16 |
| RX | GPIO17 |
| PWRKEY | GPIO4, through a transistor (many modem boards have one) |
| GND | GND |
| VCC / VBAT | **its own supply**: the SIM900 takes up to 2 A for moments. The ESP32's 3V3 pin cannot give that |

On the gate, the relay is on GPIO2. On the car, the button is BOOT (GPIO0).

## Real boards

**It was not tried on real modems yet.**

1. Put the antenna on first, and a SIM card without a PIN. The BG96's GPS needs an antenna of its own.
2. The serial line of the BG96 works at 1.8 V: use a board with a level shifter. The SIM900's is 2.8 V.
3. In `gsm_gate.ino` write the number that may move the gate, in `gsm_car.ino` the number of the gate and your MQTT server.
4. If your board has no transistor at PWRKEY, exchange `HIGH` and `LOW` for the key in `firmware/common/at.h`.
5. Many countries have switched off, or will switch off, their GSM network: ask your provider before you buy a SIM900.
6. A sender's number can be faked, and this MQTT connection is not encrypted. Do not guard a real gate with this alone.

Build: `./firmware/build.sh` (Arduino ESP32 core).
