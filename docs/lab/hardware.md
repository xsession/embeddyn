# Real hardware

Let a real board, sensor or motor take part in a run, beside the parts that are emulated or simulated. The motor on your
desk can be driven by the emulated firmware, and the real controller can drive a machine that exists only as a model.

| | |
|---|---|
| **Open it** | the button with the plug in the **RUN** group of the activity bar |
| **Needs** | something that talks: a serial port, a network address, a debug probe or a CAN adapter |
| **Works on** | the open project and its run |

!!! danger "It can move"
    A motor that a run drives can hurt somebody. Keep an emergency stop in the wiring, which cuts the power without any
    software. What this page calls *safe* is a value that is sent, not a guarantee.

![A real board in a run, armed](../images/lab-hardware.png)

## What the page shows before the first run

What is plugged into this computer stands at the left by itself, each with the uses that fit it. Nothing is opened
or driven until you choose one. (Serial numbers are blanked out in this picture.)

![The Hardware tab with probes, power meters and a CAN adapter plugged in](../images/lab/hardware-tab.png)

Is the board plugged into another computer, such as a Raspberry Pi in the workshop? See
[Hardware at another computer](stations.md).

## The four kinds

| Part | For | What it exchanges |
|---|---|---|
| **Real board** | an Arduino, an ESP32, a Pico, your own board; over a serial port or the network | lines such as `speed=1200 temperature=31.5` |
| **Real microcontroller** | a chip on an ST-LINK or another probe that OpenOCD knows | variables of its firmware, while it runs. The core is not halted, and nothing is flashed |
| **Real serial port** | a GPS, a modem, a servo bus | the bytes of a UART, to and from the emulated firmware |
| **Real CAN adapter** | motor drives, a vehicle, other nodes | the frames of a CAN bus, to and from the emulated nodes |

## Your first run with a board

1. Plug the board in. It appears at the left, under **Plugged in**. For a board in the network press **＋ Real board** and
   write its address, such as `tcp://192.168.1.20:3333`.
2. Press **Use as a board**, then **Listen, and add its numbers**. Every number that the board prints becomes a row under
   **It gives**, and a pin on the schematic.
3. Has the board something to drive? Press **＋ It takes** and say its name, the **range** that it may never leave, the
   **safe** value, and, if you like, by how much it may **change per second**.
4. Wire the pins in [Design](design.md), like those of every other part.
5. Press **Run**. The board is read, and gets its safe values. Compare **asked** (what the run wants) with **sent**.
6. Is what is asked sensible? Then press **Arm**. From now on the run drives the board, until you press **Make safe**, or
   the run ends.

No firmware yet? Write the pins into the tables (`A0 * 0.0049`, `D7`, `pwm 9`, `servo 10`) and press **Firmware for an
Arduino…**. The sketch prints the one side, obeys the other, and goes to the safe values itself when it hears nothing for
half a second.

## A real part in the place of a simulated one

Under **A real one instead of a simulated one** choose a part of the project and press **Use the real one**. The real one
gets the same signals and the same wires, so nothing else changes. **Simulate it again** brings the model back.

So you can begin with everything simulated, and replace one part after the other by the real one as it arrives.

## When the run lets go

The safe values are sent, and you have to arm again, when

- you press **Make safe**, **Make all safe**, pause the run, or it ends,
- the run falls behind the clock on the wall by more than a quarter of a second (`late`),
- the board says nothing for a second (`silent`). **When it falls silent** says whether the run then ends or goes on with
  the last numbers,
- the board reports `stop=1`, which is meant for an emergency stop that it can read.

Only a person arms. The AI assistant can run such a project, but its runs stay safe, also when the part says *arm: at once*.

## Time

Hardware does not wait. With a real part a run keeps to the clock on the wall. A project that is slower than real time
cannot do that: the page then says how many per cent of real time the run manages. Take a larger step, or a simpler model.

The way there and back is shown in milliseconds, if the board answers `ping` (the sketch does). Over a serial port at
115200 baud expect some milliseconds. A loop that has to react faster, such as the control of a current, belongs on the
board, and not in the run.

## What a line looks like

| Direction | Line | Meaning |
|---|---|---|
| from the board | `speed=1200 temperature=31.5` | numbers; one line may have several |
| to the board | `duty=40` | what to do now |
| to the board | `ping=17` | answer with `pong=17`, for the time there and back |
| from the board | `stop=1` | the emergency stop is pressed |

In the project file the same tables are one line each:

```yaml
gives: speed [rpm], temperature [°C]
takes: duty [%] 0..100 safe 0 slew 200 = pwm 9
```

For a microcontroller on a probe, what stands after `=` is a variable of the ELF file (`= axis.speed`) or a place in
memory (`= 0x20000010:f32`). It is written only if the chip runs the same program as the ELF file.

## How it was tested

Against stand-ins on the same computer: a board on a serial line and one on the network, the sketch compiled for the
computer, an OpenOCD stand-in and a virtual CAN bus. Try a new board first with its power stage switched off.
