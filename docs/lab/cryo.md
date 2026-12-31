# Cryogenics: MRI magnets, quantum computers, cryostats

Design a machine that is cold inside, see where its heat comes from, and get the list of materials and the steps to build it.
Then put its parts on the schematic and try your firmware on a cooler, a magnet or a qubit.

| | |
|---|---|
| **Open it** | the button with the snowflake in the **HW** group of the activity bar |
| **Needs** | nothing. Seven ready designs to begin from |
| **Simulated parts** | **+ Add component… › Library**, group **Cryogenics** |
| **Examples** | **Open ▾**: `cryostat-4k.yaml`, `dilution-refrigerator.yaml`, `mri-magnet-quench.yaml`. With firmware: **Complete projects › cryostat-with-firmware.yaml** |
| **Also** | `embeddyn mechatronics cryo`, and the tool `cryo` of the AI assistants |

![A dilution refrigerator: its five plates, and what heats each of them](../images/lab/cryo-dilution.png)

!!! warning "An estimate, not a permission to build"
    The Lab uses textbook formulas and handbook values. They say whether a size is about right. Vessels under pressure, safety
    valves and magnets near people must be calculated and accepted by people who are allowed to do that. Liquid helium
    and nitrogen drive the oxygen out of a room without any smell, and burn the skin.

## Your first five minutes

1. Click **Dilution refrigerator, 24 qubits**. The drawing shows its stages, each with its temperature.
2. Click a stage in the drawing. **Heat loads** opens its list: radiation, supports, wires, signals.
3. At the left choose **Drive lines**, and at the right set the attenuator at the mixing chamber to 0. **Signal lines** now shows
   100 times more noise at the qubits: they are found excited 100 times as often. The same at **Readout, in** shortens their memory (T2).
4. Press **↶**, and open **What if**: the same machine with one thing changed.
5. **Material list** says what to buy, **Checks** what is too thin or dangerous, **How to build it** the steps in their order.

## The ready designs

| Design | Cold by | Reaches | Good for |
|---|---|---|---|
| **MRI magnet, 1.5 T, helium bath** | 1500 l of helium; a cooler turns the vapour back | 4.2 K | a whole-body scanner as in a hospital |
| **MRI magnet, 1.5 T, 7 litres of helium** | a cooler, through copper | about 4 K | the same without a quench pipe |
| **Dilution refrigerator**, 24 or 100 qubits | pulse tubes, then helium-3 in helium-4 | about 8 mK | superconducting qubits |
| **4 K cryostat for a lab bench** | one pulse tube | about 3 K | detectors, samples; the best first one to build |
| **7 T sample magnet** | helium, with a jacket of nitrogen | 4.2 K | measurements in a high field |
| **Nitrogen dewar, 30 litres** | nitrogen | 77 K | learning to weld, wrap and find leaks |

## The answers

**Magnet**: the field in the middle and how even it is, the highest field on the wire and how far that is from its limit, the stored
energy, and what happens in a quench. A quench is when a piece of the wire stops being superconducting: the current heats
it, and the whole energy of the magnet becomes heat within seconds.

![The field and a quench of the MRI magnet](../images/lab/cryo-magnet.png)

**What if**: which change is worth its money.

![One thing changed at a time](../images/lab/cryo-what-if.png)

**Signal lines**: noise photons at each stage. Room temperature sends about 1000 at 6 GHz; a qubit wants less than 0.001.
Attenuators weaken the noise, but each adds that of its own temperature. This is why 20 dB sit at 4 K, 20 dB at the
cold plate and 20 dB at the coldest one, and not 60 dB at 4 K.

**Cool-down**: hours until it is cold, or the litres of nitrogen and helium for a bath.

**Materials**: what to take for what.

| For | Use | Because |
|---|---|---|
| vacuum vessel | stainless steel 304L, aluminium 6061 | tight, weldable |
| radiation shield | pure aluminium 1100 | conducts at 40 K five times as well as 6061, and is light |
| cold plates | oxygen-free copper, gold plated | conducts best; gold keeps joints good |
| supports | G-10 glass epoxy, below 4 K carbon fibre | strong and hardly conducts |
| necks and thin tubes | stainless steel | a thin wall is enough |
| wires for sensors | phosphor bronze, manganin | little heat; copper would carry a hundred times more |
| lines to the qubits | CuNi or steel above 4 K, NbTi below | NbTi has no resistance and carries no heat |
| magnet wire | NbTi up to 9 T, Nb₃Sn above | Nb₃Sn is brittle and must be baked after winding |

The tab has the numbers from 4 K to 300 K of all of them, with where they come from.

![The materials with their numbers](../images/lab/cryo-materials.png)

## Drawings of the 4 K cryostat

The design **4 K cryostat for a lab bench**, and yours that you make from it, has a tab **Drawings**: eight A3 sheets and
nine flat parts for the laser, the water jet or the mill.

![The section of the 4 K cryostat, with its parts numbered](../images/lab/cryo-drawing.png)

1. Click a sheet to see it large.
2. Open **Sizes that the design does not say**. The sizes of the cooler there are placeholders. **Take them from the drawing
   that comes with your cooler**: how deep its two stages hang decides the length of the neck and of the spacers.
3. Change the vessel, the shield or the posts at the right, and the drawings follow. If something does not fit any more, a
   line at the top says what: holes too near to each other, posts too long for the cooler, no room for the insulation.
4. **Save all of them (ZIP)**. The SVG sheets have the size of A3 paper. The DXF files are 1:1 in mm, with a layer for each kind of thread.

| Sheet | Shows |
|---|---|
| 1 | section, and the list of parts with their weight |
| 2, 3 | vacuum vessel, its flange with the groove for the O-ring |
| 4 | lid with neck, ports and screws |
| 5, 6 | shield and its top plate |
| 7 | 4 K plate with a grid of M6 threads, 25 x 25 mm |
| 8 | neck, posts of glass epoxy, their cups, spacers |

Other designs have no drawings yet: only a vessel, one shield and one plate on a two-stage cooler are drawn.

## The simulated parts

Cold machines are slow, so most of these parts have the parameter **hurry**: how many seconds pass for them in one second of the run.

| Part | What it does |
|---|---|
| **Cryocooler, two stages** | cools two stages by its curve, and has a pin for the heaters that warm them up again; trips when the cooling water is too warm; without a vacuum it only cools the room |
| **Cold plate on a strap** | a plate on a strap, with a heater |
| **Support, neck or strap** | the heat through a support or a wire between two temperatures |
| **Cryogenic thermometer** | diode, resistor, RuO₂ or Pt100: gives volts for an ADC, and warms itself when its current is too high |
| **Temperature controller for a cryostat** | PI controller with ranges for its heater |
| **Dilution unit** | condenses at 4 K, then cools to millikelvin; needs heat in the still |
| **Vacuum vessel with pumps** | fore pump, turbo pump, a leak, and cold walls that pump |
| **Helium vessel** | level, pressure, relief valve and burst disc |
| **Superconducting magnet** | ramp, persistent switch, quench |
| **Air of the room** | oxygen in the room, with an alarm |
| **Signal line to a qubit** | attenuators and cable: noise photons at the qubit |
| **Superconducting qubit** | how a pulse turns it, T1, T2 |
| **Sample in an MRI magnet** | the signal of protons in the field, as a receiver finds it |

Three sets are ready wired under **+ Add component… › System**, and as examples. Tick **real-time** before **Run**, so that you can
move the sliders while it runs:

1. **4 K cryostat.** The pumps and the cooler start together, and the controller holds the sample at 10 K. Open the leak, or let the
   water get warm.
2. **Dilution refrigerator with a qubit.** After about 45 s it is at 8 mK. A pulse of 50 ns flips the qubit. Heat the mixing chamber
   and the qubit loses its memory.
3. **MRI magnet that can quench.** The current rises to 400 A in 40 s. Set the switch heater to 0, then the target to 0: the field
   stays. Then kick it.

![The MRI magnet, ready wired, a few seconds after a kick: the current dies, the helium boils, and the oxygen in the room is gone](../images/lab/cryo-parts.png)

## A 4 K cryostat run by firmware

**Open ▾ › Complete projects › cryostat-with-firmware.yaml.** An STM32L476 replaces the ready controller. It reads three diodes and the
vacuum gauge through its ADC, switches the pumps and the cooler, and drives the heaters with PWM.

![The firmware holds the sample at 10 K](../images/lab/cryo-firmware.png)

1. Tick **real-time**, then **Run**. After about 30 s the sample is held at 10 K.
2. Set **target** to 40 K, then to 5 K.
3. Set **leak** to 20, or **cooling water** to 45 °C. The firmware switches off what could do harm and says why in the **log**.
4. Set the leak or the water back, then **switch** to 0: it warms everything up. Set it to 1 to cool again.

The source, the wires and what to change for a real cryostat are in the
[folder of the project](https://github.com/xsession/embeddyn/tree/main/examples/mechatronics/projects/cryostat-with-firmware).

For your own firmware: wire the thermometer's **volts** to an ADC pin and a PWM or DAC pin to the heater. Give your controller the
same **hurry** as the parts, or it is hundreds of times too slow for them.

## From the command line

```bash
embeddyn mechatronics cryo                                 # the ready designs and yours
embeddyn mechatronics cryo dilution                        # temperatures, heat loads, checks
embeddyn mechatronics cryo dry --steps --parts parts.csv   # how to build it, and the material list
embeddyn mechatronics cryo dry --drawings drawings           # sheets (SVG) and flat parts (DXF)
embeddyn mechatronics cryo mri --example mine.cryo.yaml    # a file to change
embeddyn mechatronics cryo mine.cryo.yaml --json           # everything, for a program
```

Your designs are `<name>.cryo.yaml` in `~/.local/share/embeddyn/cryo`, or in the folder of `EMBEDDYN_CRYO_DIR`.

## How good the numbers are

| Compared with | Lab | Published |
|---|---|---|
| steel 304, 4 to 300 K, conductivity added up | 30.3 W/cm | 30.6 W/cm |
| 30 layers of insulation, 300 to 50 K | about 1 W/m² | 1 W/m² (CERN) |
| 10 layers, 50 to 4 K | about 0.04 W/m² | 0.05 W/m² (CERN) |
| a long thin coil's inductance | 2 % low | the formula with Nagaoka's factor |

Not in the model:

* stress of the coils on each other, and shims that make the field even
* helium that cools the wire in a quench: the real one stays a little cooler
* vibration of the cooler, and heat from magnetic fields that change
* tilted pulse tubes, which cool much less

Prices are for orientation, not offers.

Sources: [NIST material properties](https://trc.nist.gov/cryogenics/materials/materialproperties.htm);
capacity curves of the [PT415](https://bluefors.com/wp-content/uploads/2023/09/PT415-RM-Capacity-Curve.pdf) and
[PT420](https://bluefors.com/wp-content/uploads/2023/09/PT420-RM-Capacity-Curve.pdf) and the [RDK-415D](https://shicryogenics.com/?p=79);
[cryostat design at CERN](https://arxiv.org/pdf/1501.07154);
[wiring of a 100-qubit refrigerator, Krinner et al.](https://arxiv.org/abs/1806.07862).
