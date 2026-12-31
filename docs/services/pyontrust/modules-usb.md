# USB and USB-C power

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/pyontrust/docs/modules/usb.md. Do not edit here. -->
!!! info "This page belongs to Test bench (pyontrust)"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/modules/usb.md`](https://github.com/xsession/pyontrust/blob/245357b00c7de4f1e2c86cbfe062522ab19d521a/docs/modules/usb.md). To change it, change it there.


Two pages of the group **Measure** listen to USB. Both only listen: nothing is ever sent to a device or a charger.

| Page | Answers |
|---|---|
| **USB**, `/usb/` | Why does the device not start? What is it asked, what does it answer, what is damaged? |
| **USB-C power**, `/usbpd/` | What does the charger offer, what does the device take, what does the cable carry, does the voltage follow? |

Both have the button **Show the example**, so they can be tried without hardware (on the USB page it is in the tab **File**).

## The USB page

![The USB page: a serial adapter starts; the configuration descriptor is open at the right](assets/docs-images-usb-analyser.png)

### Where the traffic comes from

| Tab | Speed | What it needs |
|---|---|---|
| **This computer** | all | Linux with the kernel's USB monitor (`usbmon`). **Turn the USB monitor on…** loads it and lets your user read it; the system asks for your password. It lasts until the next restart |
| **On the wire** | low (1.5 Mbit/s) and full (12 Mbit/s) | an Analog Discovery with GND, D+ and D− on its digital inputs. Also between two devices that are not this computer |
| **File** | all | a `pcap` or `pcapng` file of Wireshark, tcpdump, USBPcap (Windows), or a hardware analyser |

The Analog Discovery **cannot read high speed (480 Mbit/s)** or USB 3. Use **This computer**, or open the file of a high speed analyser.

What each way can see is different:

- **This computer** shows what the driver asked and got. Damaged packets are repeated by the hardware before that, so they are not seen.
- **On the wire** shows each packet with its checksum, but in short looks: about 0.16 ms at full speed and 1.3 ms at low speed,
  each begun by a packet. What lies between two looks is missing. This is good for finding damaged packets, a
  device that does not answer, or the wrong speed; to follow a whole start, use **This computer**.

!!! warning
    A capture holds everything that was sent, also what was typed on a keyboard. Look before you pass a file on.

### Find out why a device does not start

1. In **This computer** leave **All devices** chosen and press **Listen**.
2. Plug the device in. Wait a few seconds and press **Stop**.
3. Read **What is wrong**. A click on a line goes to its transfer.
4. In **Transfers**, a normal start is: `GET_DESCRIPTOR device`, `SET_ADDRESS`, the descriptors again, then `SET_CONFIGURATION`. The last line before the silence shows where it stops.

Usual findings:

| Finding | Look at |
|---|---|
| `SET_ADDRESS` again and again | the supply voltage when plugging in, a reset or crash of the firmware |
| the device does not answer | the clock of the USB peripheral, D+ and D− swapped, the endpoint is not armed |
| CRC16 is wrong, bit stuffing is wrong | the clock's accuracy, the traces, a bad cable |
| STALL: the device refuses this request | a request the firmware does not know. Grey: normal, for example for the device qualifier of a full speed device |

**Save for Wireshark** writes a `pcap` file.

## The USB-C power page

![The USB-C power page: 20 V are agreed, the offers of the charger, VBUS over time and the messages](assets/docs-images-usb-pd.png)

### Connect it

Put a USB-C breakout board between charger and device.

| Analog Discovery | Breakout |
|---|---|
| GND (also 1− and 2−) | GND |
| 1+ | CC1 or CC2: only one of them is used, depending on how the plug lies |
| 2+ | VBUS |

!!! warning
    The inputs bear 25 V. Chargers of more than 100 W can put 28, 36 or 48 V on VBUS: use a 10:1 probe and choose it under **VBUS probe**.

### Listen

1. Press **Listen** and wait until the page says **Listening**.
2. Plug the charger in. Charger and device agree within the first second, so listening has to begin first.
3. **Agreed** shows voltage, current and power, and the measured VBUS. **Offered** shows what the charger can do; the chosen line is marked.

If **CC rests at 0 V**, take the other CC contact. If there are messages but no offers, listening began too late: unplug and try again.
The line above the results says so if samples were lost.

**Messages** is the whole talk. Choose one to see its content and the voltage of the CC wire during it. **Open a CSV…** reads a recording
of another scope: time in s, CC in V and, if measured, VBUS in V, with at least 1 million samples per second.

While the page listens, the scope inputs of this Analog Discovery are not free for other pages, and its generator has to be off.

On Linux the page also lists the USB-C ports of the computer itself, if its firmware reports them.

## How far it was tested

- The decoders are tested with made-up signals (wrong clock, noise, pieces cut anywhere), known checksums, and files of all supported kinds. Damaged files are refused.
- An Analog Discovery 3 was read for 22 s at 1 MS/s on two channels without a lost sample. On a busy USB hub samples can be lost.
- **Not yet tried:** a real USB device on the wire, a real charger, and the kernel's USB monitor.

## From Python

```python
from pathlib import Path
from pyontrust.analysis.usb import capture, transfers

result = transfers.analyse(capture.read(Path("start.pcapng").read_bytes())["rows"])
for row in result["rows"]:
    print(f"{row['t']:.6f}", row["text"], row["error"])
```

The code is in `pyontrust.analysis.usb`: `packets` (the wire), `transfers` (what it means), `capture` (files and `usbmon`), `pd` (Power Delivery).
Tests: `python -m pytest tests/usb_tests` (no hardware needed).
