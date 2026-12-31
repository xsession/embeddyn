# Mobile network modems: SIM900 and BG96

The Lab has the **SIM900** (GSM) and the **BG96** (LTE-M, NB-IoT, GSM and GPS). Your firmware talks to them in AT commands as to the real modules.
The mobile network is emulated: **nothing leaves this computer and nothing costs money.**

## Try both

1. **Open ▾ › Complete projects › gsm-modems.yaml**, then **Run**.
2. When the car says that it is connected (after about 15 seconds of machine time), click **Car: button to the gate**. The gate opens and answers.
3. Pull **Car: mobile signal** down to -120 dBm. The car loses the network, and connects again when you push it back up.

![The open gate, and what the car and its modem say](../images/lab/modems.png)

[Wires, programs and what to change for real boards](https://github.com/xsession/embeddyn/tree/main/examples/mechatronics/projects/gsm-modems).

## On your own board

Add a part of kind `modem` ([how to make a board](../guides/your-own-board.md)):

```yaml
parts:
  - {id: gsm, kind: modem, model: SIM900, pins: {bus: uart1, pwrkey: GPIO4}, key: high}
```

- `model`: `SIM900` or `BG96`.
- `pwrkey`: leave it out and the modem is on from the start. `key: high` is for boards with a transistor at that pin.
- `status`: a pin that reads whether the modem is on. High on the SIM900, **low** on the BG96.

The board then has a slider for the signal, and with a BG96 for its position and satellites.

## What works

| | SIM900 | BG96 |
|---|---|---|
| Switching on and off by PWRKEY | 1 s, 1 s | 0.5 s, 0.65 s |
| Baud rate | finds it itself | 115200 |
| Network, signal, SIM card, PIN | yes | yes |
| Text messages (text mode) | yes | yes |
| TCP and UDP | one connection or eight | up to twelve |
| HTTP | yes | yes |
| MQTT | no, as on the real one | yes |
| Position | no, as on the real one | yes |
| Being called | rings, no voice | no |

A message to the number of another modem in the same project arrives there. All BG96 on the same MQTT server hear each other.

From the Renode monitor you can play the outside world:

```text
sysbus.modem ReceiveSms "+15550123" "hello"
sysbus.modem Ring "+15550123"
sysbus.modem Publish "cars/1/command" "stop"
sysbus.modem SmsLog
sysbus.modem Commands
```

`Ring` is for the SIM900 and `Publish` for the BG96. `HttpBody` is what the server answers to an HTTP request; it sends everything else back as it came.
`Hosts "example.com=10.0.0.1"` gives a name an address.

## How far to trust it

- **After the makers' manuals:** commands, answers and messages. The BG96's TCP commands are from the manual of its relative EC20.
- **Simple rules:** times to switch on, to find the network and to answer are typical ones.
- **Not emulated:** encryption (TLS), power saving, PDU mode, voice, and the many commands that the model does not know: it answers `ERROR`, and the log says which.
