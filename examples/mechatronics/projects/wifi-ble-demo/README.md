# Wi-Fi and Bluetooth: two ESP32 and an ESP8266

The emulated chips have radios, and unchanged firmware uses them. Here an ESP32 is the hub, and two others report to it.

| Board | Program | What it does |
|---|---|---|
| hub | `esp32_hub` (Arduino) | opens the Wi-Fi network `embeddyn-lab` with WPA2, gives out addresses, answers readings; the newest one can be read over Bluetooth too |
| station | `esp32_station` (Arduino) | finds the hub over Bluetooth and connects, joins the network, sends a reading every half second |
| esp8266 | `esp8266_station` (ESP8266_RTOS_SDK) | joins the network and sends a reading every half second |

## In the Lab

**Open ▾ › Complete projects › wifi-ble-demo.yaml**, then **Run**. After about five seconds of machine time both have joined. A second of theirs takes the computer about ten.

- Pull **distance from the hub**. The lines on the map get thinner. At 300 m about half of the readings stay without an answer, at 500 m all of them.
  Pull it back: readings are answered again at once, and Bluetooth connects anew.
- **Packets lost by disturbance** does the same to all of them. Wi-Fi repeats what was lost, so 20 % is hardly seen.
- Click a board on the map and press **Radio off**.

## Real boards

It was not tried on real boards yet. Change `kPassword` / `PASSWORD` in all three programs first: the one here is known to everybody.

- ESP32: `./firmware/build.sh` with arduino-cli and the Arduino ESP32 core (tried with 4.0.0)
- ESP8266: `IDF_PATH=<sdk> ./firmware/build_esp8266.sh` with ESP8266_RTOS_SDK 3.4, then `python -m esptool --chip esp8266 write_flash 0x0 esp8266_station.bin`: the file is the whole flash
