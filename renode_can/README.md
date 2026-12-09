# Renode CAN backend for Mediso CANopen applications

`cantools.renode_can` is a python-can backend that connects the normal Mediso
CANopen/GUI stack to a CAN bus inside a Renode emulation.

It implements the same practical interface as the CANUSB backend. Existing GUI
code can continue to call:

```python
network.connect(bustype='canusb', baudrate=500)
```

When the Renode endpoint environment variable is configured, `cantools.canusb.Bus`
transparently redirects to this backend. No GUI code changes are required.

## Requirements

- Python with `python-can` and the normal `mediso_packages` dependencies.
- Renode 1.17 or newer.
- A Renode machine containing a `CAN.CANExternalControlBus` peripheral.
- The emulated MCU CAN peripheral and the external-control CAN peripheral must
  be connected to the same Renode CAN hub.
- Renode must export an External Control server and must not start free-running
  emulation by itself; the Python backend advances virtual time with `RunFor`.

The External Control server accepts only one active client. One GUI/test
process can use a Renode instance at a time. The same connection cannot be
shared with a simultaneous embeddyn co-simulation client.

## Renode platform setup

Example from embeddyn:

```text
machine LoadPlatformDescriptionFromString "can1: CAN.STMCAN @ sysbus <0x40006400, +0x400>"
machine LoadPlatformDescriptionFromString "extcan: CAN.CANExternalControlBus @ sysbus"
emulation CreateCANHub "canHub"
connector Connect sysbus.can1 canHub
connector Connect sysbus.extcan canHub
```

For an STM32 bxCAN peripheral use `sysbus.can1`. For a C2000 eCAN peripheral
use the corresponding C2000 CAN peripheral name, for example `sysbus.ecana`.

The embeddyn STM32 example is:

```text
E:\GIT\embeddyn\examples\mechatronics\renode\stm32l476-servo-can.resc
```

It creates machine `l476` and external CAN peripheral `extcan`.

## Starting Renode

A headless Renode instance can be started like this:

```powershell
& E:/GIT/embeddyn/build/renode-1.17/renode_1.17.1-portable/renode.exe `
  --disable-gui --plain -P -1 `
  -e 'logLevel 0; $quantum="0.001"; include @E:/GIT/embeddyn/examples/mechatronics/renode/stm32l476-servo-can.resc; emulation CreateExternalControlServer "embeddyn" 21234'
```

Notes:

- Do not use `--console` for an unattended background process on Windows: when
  standard input closes, the console Monitor may terminate the whole Renode
  process. `--disable-gui --plain -P -1` keeps Renode running headlessly.
- `CreateExternalControlServer "embeddyn" 21234` listens on TCP port `21234`.
- The `.resc` file must not call `start`; the Python backend controls virtual
  time.
- `logLevel 0` avoids a large amount of per-`RunFor` logging and improves
  performance.
- `$quantum="0.001"` is suitable for this CAN test. Smaller emulation quanta
  can be very expensive because External Control advances time in small steps.

## Configuring mpython

Set `CANUSB_RENODE` before starting a GUI or test program:

```powershell
$env:CANUSB_RENODE="127.0.0.1:21234/l476/extcan"
python .\app\<NormalGui>\main.py
```

Endpoint format:

```text
host:port/machine/peripheral
```

For the STM32 example:

```text
127.0.0.1:21234/l476/extcan
```

The machine name comes from the Renode script, for example:

```text
mach create "l476"
```

`renode://` and `tcp://` URL prefixes are also accepted:

```powershell
$env:CANUSB_RENODE="renode://127.0.0.1:21234/l476/extcan"
```

`RENODE_CAN` is accepted as an alternate endpoint variable.

## Optional tuning variables

| Variable | Default | Meaning |
|---|---:|---|
| `CANUSB_RENODE_QUANTUM_US` | `20000` | Virtual time advanced by one `RunFor` request, in microseconds |
| `CANUSB_RENODE_SPEED` | `1` | Target virtual-time speed relative to wall-clock time |
| `CANUSB_RENODE_DRIVE_TIME` | `1` | Set to `0`/`false` to disable automatic time advancement |
| `CANUSB_RENODE_HOST` | `127.0.0.1` | Host fallback when not present in endpoint |
| `CANUSB_RENODE_PORT` | `21234` | Port fallback when not present in endpoint |
| `CANUSB_RENODE_MACHINE` | empty | Machine fallback; normally use the endpoint instead |
| `CANUSB_RENODE_PERIPHERAL` | `extcan` | Peripheral fallback |

The quantum is a trade-off:

- small values give lower event latency but much higher TCP/protocol overhead;
- large values reduce overhead and usually run closer to real time, but add
  latency to CAN event delivery and host-to-firmware frames.

The 20 ms default was chosen because it worked reliably in the Windows/Renode
1.17.1 test setup. For lower latency try 5-10 ms:

```powershell
$env:CANUSB_RENODE_QUANTUM_US="10000"
```

The emulation may still run somewhat slower or faster than exact wall-clock
real time depending on the firmware, platform quantum, host CPU and Renode
logging configuration.

## Test application

A self-contained test application is included:

```text
mediso_packages/cantools/renode_can/test_app.py
```

It tests the normal GUI-compatible connection path by calling
`Network.connect(bustype='canusb')`, then checks both CAN directions using the
`rc-servo-l476` demo firmware:

- firmware status frames: CAN ID `0x101`;
- host fault-clear command: CAN ID `0x200`, payload `01`.

Run it against an already running Renode instance:

```powershell
python C:\Users\livanyi\Desktop\WORK\GIT\mpython-worktree\mp-worktree-ed-3506\mediso_packages\cantools\renode_can\test_app.py `
  --endpoint 127.0.0.1:21234/l476/extcan `
  --duration 4
```

Or let the test application start Renode itself:

```powershell
python C:\Users\livanyi\Desktop\WORK\GIT\mpython-worktree\mp-worktree-ed-3506\mediso_packages\cantools\renode_can\test_app.py `
  --start-renode `
  --renode-exe E:/GIT/embeddyn/build/renode-1.17/renode_1.17.1-portable/renode.exe `
  --resc E:/GIT/embeddyn/examples/mechatronics/renode/stm32l476-servo-can.resc `
  --endpoint 127.0.0.1:21234/l476/extcan `
  --duration 4
```

The paths can also be supplied through environment variables:

```powershell
$env:RENODE_EXE="E:/GIT/embeddyn/build/renode-1.17/renode_1.17.1-portable/renode.exe"
$env:RENODE_RESC="E:/GIT/embeddyn/examples/mechatronics/renode/stm32l476-servo-can.resc"
```

Useful options:

```text
--backend canusb|renode       default canusb; tests the transparent GUI path
--duration SECONDS            total collection time
--baseline-time SECONDS       maximum wait for the initial firmware fault
--no-command                  receive-only test
--no-require-clear-effect     do not require firmware fault-clear evidence
--renode-startup-wait SECONDS maximum Renode startup wait
```

Set `RENODE_TEST_VERBOSE=1` to print captured Renode output when the test
application stops Renode.

### Expected demo behavior

In the simple Renode-only setup the analog feedback input is not driven, so
the firmware eventually detects a servo stall and reports:

```text
fault=1 pulse=0
```

The test then sends:

```text
CAN ID 0x200, data 01
```

The firmware clears the fault and the next status frames change to:

```text
fault=0 pulse=611
```

Because the feedback stimulus is still absent, the firmware re-latches the
fault after its normal fault-detection delay. That re-fault is expected and is
useful evidence that the command really reached the emulated firmware.

A passing test ends with output similar to:

```text
Result:
  status frames received: 25
  firmware fault seen:    yes
  transmit check:         verified: firmware fault was cleared after the command
  verdict:                PASS
```

The process exit code is `0` for PASS.

## Demo frame format

The `rc-servo-l476` demo firmware sends 8-byte status frames on `0x101` every
100 ms of firmware time:

| Bytes | Type | Meaning |
|---|---|---|
| 0-1 | little-endian int16 | setpoint in 0.01 degree units |
| 2-3 | little-endian int16 | feedback in 0.01 degree units |
| 4-5 | little-endian uint16 | servo pulse in microseconds |
| 6 | signed int8 | trim in 0.1 degree units |
| 7 | uint8 | latched fault flag |

The firmware accepts a fault-clear command on `0x200` when `data[0] == 1`.

## Explicit backend usage

The transparent CANUSB redirection is the recommended GUI path. For direct
experiments, the backend can also be selected explicitly:

```python
import can
import cantools.can_network  # registers the backend

bus = can.Bus(
    bustype='renode',
    renode='127.0.0.1:21234/l476/extcan',
    baudrate=500,
)
```

or:

```python
from cantools.renode_can import Bus

bus = Bus(renode='127.0.0.1:21234/l476/extcan', baudrate=500)
```

## Current limitations

- Classic CAN frames up to 8 data bytes are supported.
- Remote frames are not encoded by the current Renode External Control CAN
  interface and are rejected on transmit.
- Extended frames can be received, but the interface does not carry an explicit
  extended-ID flag; the backend currently treats IDs above `0x7FF` as extended.
- CAN FD frames are not the intended use case for this CANUSB-compatible path.
- Only one External Control client can be connected to one Renode server.
- The backend advances Renode time. Do not also run the emulation freely from
  the Renode Monitor.

## Troubleshooting

### `cannot connect to Renode External Control`

Check that:

1. Renode is still running;
2. the port matches the endpoint;
3. the Renode output contains `Listening for connections on port`;
4. no other GUI/test process is already connected.

### `cannot open CAN peripheral ... on Renode machine ...`

The machine or peripheral name is wrong. Check the `.resc` file:

- `mach create "l476"` means machine `l476`;
- `extcan: CAN.CANExternalControlBus @ sysbus` means peripheral `extcan`.

### Renode starts and immediately exits

Do not use `--console` for an unattended background process. Use:

```text
--disable-gui --plain -P -1
```

### No frames arrive

Check that:

- both `sysbus.can1`/`sysbus.ecana` and `sysbus.extcan` are connected to the
  same CAN hub;
- the firmware was loaded;
- the driver is driving time (`CANUSB_RENODE_DRIVE_TIME` is not disabled);
- the firmware actually initializes its CAN peripheral.

### The emulation is very slow

- Set `logLevel 0` in the Renode startup command.
- Increase `CANUSB_RENODE_QUANTUM_US` to `10000` or `20000`.
- Avoid very small Renode global quanta unless GPIO/analog precision requires
  them.
- Do not print/log every CAN frame inside Renode.
