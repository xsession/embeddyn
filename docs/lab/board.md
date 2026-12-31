# Fast signals and supplies of a board

Checks a KiCad board before you order it: do the fast traces have the right impedance, are pairs and buses equally long,
does the supply reach every chip, and do the capacitors keep it quiet?

| | |
|---|---|
| **Open it** | the antenna button of the activity bar, or **Alt+3**, then **Board** |
| **From KiCad** | the button **Check signals and power** in the PCB editor sends the open board, saved or not ([install the plugin](rf.md#kicad)) |
| **Needs** | the `rf` extra (NumPy, SciPy) |
| **Works on** | a `.kicad_pcb` file, or the board that KiCad sent. The board itself is never changed |

![The Board page: a clock trace that crosses a gap between two planes, with the places to fix numbered on the board](../images/lab/board-signals.png)

## Your first five minutes

1. Press **Alt+3**, choose **Board**, then **Example**. A small USB sensor board opens. It has faults on purpose.
2. **Fast signals** lists the traces that matter, by interface. `SENS_CLK` has a cross. Choose it: the places to fix are
   numbered on the board and in the list below it. Click a line to go to its place.
3. Open **Length matching**. The table says how many millimetres `USB_DN` and the QSPI lines need.
4. Open **Supplies** and press **Calculate the drop**. The board is coloured by the voltage that is lost on the way.
5. Press **Calculate the impedance**. The curve is what the chip sees; in the red area there is too much noise.
   **What would help** names the capacitors to add.

## Fast signals

Signals are recognised by their names: USB 2.0 and 3, PCI Express, HDMI and DisplayPort, Ethernet, MIPI, LVDS, DDR, SD card,
QSPI, RGMII, radio and clocks. Net classes of the KiCad project are read as well. If a name says nothing, press **Show … more**, choose the
trace and set its **Kind**.

**What it must keep** starts with the usual values of the interface. The layout guide of your chip comes first: type its
values and press **Apply**. They are kept for this board.

What is checked:

| Check | Why it matters |
|---|---|
| Impedance of every piece of the trace, alone or as a pair | a step reflects part of the signal |
| A gap in the plane under the trace, or a change from one plane to another | the return current has to go around: noise and radiation |
| A via that changes the reference, without a ground via or capacitor nearby | the same |
| Branches and open ends | they echo |
| Difference in length inside a pair, and where it begins | the two halves arrive one after the other |
| Neighbours that run beside it for long | their edges appear on this trace |

A wrong impedance on a trace that is short for its rise time is listed in grey: it does no harm at this edge.

**Trace** gives length, delay and loss, **Noise from neighbours** the share of a neighbour's swing that arrives. Below them are
the waveform at the receiver, the eye, and the impedance along the trace as a reflectometer would show it. **Driver and
receiver** sets who drives and how strongly; a series resistor on the board is included.

Where the impedance is wrong, the finding also names the width that would be right on that layer.

## Length matching

![Length matching: the members of a group with the millimetres each one lacks](../images/lab/board-matching.png)

Pairs and buses are compared by **delay**, not only by length, because a signal is faster on an outer layer than inside. The
table says how much to add to which trace. To put traces into one group, give them the same name under **Group**.

## Supplies

![Voltage drop: the copper coloured by the voltage lost on the way](../images/lab/board-drop.png)

**Voltage drop** solves the current through the real copper: zones, traces and vias, the way there and the way back through
ground. It shows the voltage at each part, the traces that get warmest and the vias with the most current. Who feeds and who takes is
guessed from the reference letters. Check it, and type the real currents: the result is only as good as they are.

![Supply impedance: the curve that a chip sees, the target, and the capacitors that would help](../images/lab/board-impedance.png)

**Impedance** (power distribution network, PDN) is what a chip sees when its current changes suddenly. The target is the allowed ripple divided by the current step. The planes
count as capacitance and with their resonances, each capacitor with its own inductance and that of its mounting. Untick a
capacitor to see what the board would do without it. Ceramic capacitors lose capacitance under voltage: **Capacitance left** takes
that off.

## Back to KiCad

**Rules for KiCad** saves a `.kicad_dru` file with widths, gaps and lengths. Put its text into **Board Setup > Custom
Rules**; KiCad's own rule check then watches them while you route. After a change in a file, press **Read again**. From
KiCad, press the plugin's button again.

!!! note
    The KiCad button has been tested against a stand-in for KiCad's interface, not yet in a running KiCad. Opening a `.kicad_pcb` file does not need the plugin.

## How far to trust it

The impedance is calculated from the cross-section of the trace by a finite-element solver. The project's tests hold it against published formulas for lines on
outer and inner layers, and the resistance of copper, the capacitance of planes and their first resonance against theirs. It has not been compared with HyperLynx, nor with a measured board.

- The result depends on the **stackup**. The tab **Layers** shows what was read: take thickness and εr from your board
  maker, and enter them in KiCad under **Board Setup > Physical Stackup**.
- Drivers and receivers are a voltage, a resistance and a capacitance. IBIS models are not read.
- Vias are simple. Above some 5 GHz (USB 3, PCI Express), send the critical part to a 3-D field study with **RF field
  study of the selection** in KiCad.
- The planes are taken as a rectangle of the same area. The height of the resonance peaks is an estimate; which
  capacitors help is not affected much.
- The warming of traces is the usual rule for outer and inner layers (IPC-2221), not a thermal simulation.

## Related

- [RF / EMC](rf.md): the other modes of this workspace, and the KiCad plugin
- [Test bench](../tools/pyontrust.md): when the board is there, its USB traffic and USB-C power can be watched with pyontrust
