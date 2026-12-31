# Antenna designer

Draw an antenna from its sizes or wire by wire, see at once how well it is matched and where it sends, let the Lab find the sizes, and
put it on the schematic: as a part with a 3-D body that sends to and hears other antennas, or stands before a radar.

| | |
|---|---|
| **As a part** | **+ Add component… › Antenna** |
| **As a design page** | [RF / EMC](rf.md), mode **Antennas and radar**, tool **Antenna designer** |
| **Ready parts** | **Library**, group **Radar and antennas**: **Dipole**, **Ground-plane**, **Yagi**, **Helix**, **Patch antenna** |
| **Example** | **Open ▾**: `radio-link.yaml`; ready wired also under **System › Radio link with a Yagi** |

![A Yagi for 433 MHz with its currents and its beam](../images/lab/antenna-designer.png)

## Your first five minutes

1. **+ Add component… › Antenna**, then **Yagi**. Its sizes are for 433 MHz, and the figures are there within a second.
2. Write your own **Frequency** and press **Sizes for this frequency**.
3. Look at **SWR**: 1 means that all power goes into the antenna, 2 that 11 % comes back. The green part of **Match over the
   frequency** is where it stays below 2.
4. Choose **gain, with a good match** and press **Tune**. Before and after stand below the button; **Undo tuning** goes back.
5. Give it a name and press **Add to the schematic**. It comes with its 3-D body on a mast.

![The shapes one can start from](../images/lab/antenna-shapes.png)

## The shapes

| Shape | Good for |
|---|---|
| **Dipole**, **Folded dipole**, **Square loop** | simple, to both sides; the folded one for a 300 Ω line |
| **Yagi**, **Moxon**, **Quad** | a beam from rods or wire loops |
| **Ground plane**, **Discone** | upright waves, even all around; the discone over a very wide band |
| **Whip on metal**, **Inverted F** | on a car roof or a large metal case |
| **Helix**, **Crossed dipoles** | round polarisation, for satellites |
| **Log-periodic** | the same beam over a wide band |
| **Patch**, **Horn** | circuit boards and microwaves. These two come from formulas, the others from the solver |
| **My antenna** | your own wires |

## Changing it

- **Sizes**: the figures follow what you type. Tick **hold** at a size that tuning must leave alone.
- **Change it wire by wire** turns a shape into single wires. Type their ends, or drag them in **Front**, **Side** and **Top**. Ends at the
  same place are joined and move together. **＋ Wire** adds one, **Fed wire** says which one the cable goes to.
- **Tune** changes sizes until it gets no better. Of single wires it changes the length of each one that stands free, and the size of the
  whole if some are joined. A better match may not cost more than about half a decibel of the beam.
- The colours of the wires are their current; the shape around them is the beam.

**Touchstone .s1p** is the match for the [Design](rf.md) mode or a network analyser, **NEC file** opens in other antenna programs, and
**Cutting list** has the length of every piece.

## On the schematic

![The Yagi listens to a dipole three kilometres away](../images/lab/radio-link.png)

Open **radio-link.yaml**, tick **real-time**, press **Run** and pull **turn** to 30°: the level is highest there, where the sender is. From
the side the Yagi hears next to nothing.

| Pin | |
|---|---|
| `turn`, `tilt` | where it is turned to, by a slider, a motor or your firmware; `turn_rate` says how fast it gets there |
| `power`, `frequency` | what goes into it. 0 W: it only listens. Without a frequency it is the one it was made for |
| `gain`, `swr`, `reflected`, `radiated` | how it does at this frequency |
| `received`, `heard_from` | how strong the strongest other antenna arrives, in dBm, and from which direction |

All antennas on the bus `air` hear each other. The level takes in distance, both beams, both mismatches, the polarisation, cable losses
and the place each one has: `east`, `north` and `height` in metres. Wire **uart:pattern** to a **Beam pattern** instrument to see the beam.

For a [radar](radar.md), put `beam` of the antenna on the radar's `beam` bus, and wire `angle` and `elevation` to the radar.

## How far to trust it

- The solver is a method of moments for thin wires, like NEC. Its tests hold it to known values: a dipole of 73 Ω, a monopole of half
  of it, Yagis measured by the US National Bureau of Standards within 0.5 dB, and the power sent equals the power put in.
- Wires are round and bare. Insulation, a circuit board near the antenna, a boom of metal and your hand all move the frequency down:
  build it a little too long and trim it.
- Ground is a large sheet of metal. Real earth takes some of the power and lifts the beam.
- The feed has no size of its own. Coax without a choke becomes part of a real antenna.
- Patch and horn are formulas; solve a patch in the **3-D field** mode when it matters.
- The link between two parts is a free line of sight: no mirror image from the ground, no walls.

## If something is not right

| You see | Do this |
|---|---|
| **… comes back** in an orange line | press **Tune**, or add a matching network in **Design › Synthesis** |
| **too thick for its length** | thinner wire, or longer |
| **fed at an open end** | put **Fed at** between 0 and 1, or join a wire there |
| Tuning ends with a poor match | release a held size, or begin with **Sizes for this frequency** |
| `received` stays at −174 dBm | the other antenna sends nothing: give it `power`; or it is far from the frequency this one was made for |
| Much weaker than expected | one lies level, the other stands upright: tilt or turn one of them, or use the same kind |
