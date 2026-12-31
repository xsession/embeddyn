# Radar and beam-forming arrays

Turn a dish and see on a radar screen what it finds, or let phases move the beam of an array that stands still. The parts go on
the schematic like any other, stand in the 3-D view with their beam, and can be driven by your own motors and firmware.

| | |
|---|---|
| **Parts** | **+ Add component… › Library**, group **Radar and antennas** |
| **Ready wired** | **+ Add component… › System**: **Rotating dish radar**, **Beam-forming array radar**, **Dish on a stepper motor** |
| **Examples** | **Open ▾**: `rotating-dish-radar.yaml`, `beam-forming-array.yaml` |
| **Design pages** | [RF / EMC](rf.md), mode **Antennas and radar** |

![The dish follows an aircraft: its beam in the 3-D view, and the radar screen with the track](../images/lab/radar-dish.png)

## Your first five minutes

1. **Open ▾** and choose **rotating-dish-radar.yaml**. Tick **real-time** and press **Run**.
2. Look at the **Radar screen**. The line goes round with the dish. Echoes glow until it comes by again; orange squares are
   plots, white circles are tracks with their speed. After three turns two aircraft and a ship have a track.
3. Press **3-D view**. The dish turns, and the lobe before it is its beam: the longer, the more gain. 1 m there is 2 km.
4. Pull **mode** to 2. The dish stops turning and follows the oldest track; **select** takes another one by its number.
5. Put **mode** back to 0 and pull **tilt** to 30°. The beam passes over everything, and the tracks end after 9 s.
6. Pull **rpm** to 60. Fewer pulses meet each target in a turn, so weak ones are missed now and then.

Point at the screen for bearing and distance; point at a track for its speed and course.

## The parts

| Part | What it does |
|---|---|
| **Rotating dish antenna**, **Round dish antenna** | a reflector on a turntable. Its own drive follows `rpm`; with `drive: shaft` a motor of the schematic turns it through `gear`, and `load` goes back to the motor. Wind pulls at it |
| **Beam-forming array antenna** | up to 64 × 64 elements. `azimuth` and `elevation` steer the beam in the panel; taper, phase shifter bits, dead elements; `null_on` makes it deaf towards `null_azimuth` |
| **Radar transmitter and receiver** | pulses, noise, ground echoes, what moves taken from what stands still, a threshold that follows the noise, false alarms, the horizon |
| **Tracker** | joins plots to tracks and tells where the chosen one is |
| **Program: turn the dish** | round (0), to and fro over a sector (1), after a track (2) |
| **Program: move the array's beam** | row by row (0), the same with looks at a track in between (1), the track alone (2) |
| **Aircraft**, **Ship**, **Aircraft with a jammer** | targets with place, speed, course and echo area. `speed` and `course` are inputs, too |
| **Radar screen**, **Beam pattern** | the two instruments |

An antenna, a radar, a tracker and the targets find each other over three buses: `beam`, `sky` and `plots`. A new target is
on the `sky` bus as soon as you place it. For a second radar in one project, give its antenna and tracker buses of their own.

To steer the dish with your firmware, leave the program out: wire the encoder pins `north`, `counts` or `angle` to the chip
and its motor to `shaft`. The set **Dish on a stepper motor** shows the motor side.

## A jammer, and a null against it

![A jammer's noise comes in through every side lobe](../images/lab/radar-jammed.png)

Open **beam-forming-array.yaml** and run it. The jammer in the north-east sends 200 W for each MHz. In its own direction nothing
can be seen, and in others its noise comes in through the side lobes: the bright spokes.

Pull **null_on** to 1. The array changes phases and amplitudes so that it hears nothing from there. The spokes get weaker and the targets come back:

![The same with a null towards the jammer](../images/lab/radar-null.png)

## Design your own antenna

The mode **Antennas and radar** of [RF / EMC](rf.md) has an [antenna designer](antenna.md) for wires, patches and horns, and four tools for
arrays, dishes and radars. Results follow what you type, and **Place … on the
schematic** makes a part with these values.

| Tool | What it answers |
|---|---|
| **Beam-forming array** | beam, side lobes, gain and EIRP; second beams from too much spacing; what phase shifter bits and dead elements cost; how the beam moves with frequency; the setting of every element, also as CSV |
| **Finding directions** | where waves come from: by the sum of all elements, by Capon's method, by MUSIC |
| **Dish antenna** | gain, beam, where the efficiency goes, how smooth and how well aimed it must be, what wind does to it |
| **Rotating radar** | how far it sees what, how many pulses meet a target, what it can tell apart |

![An array of 16 by 8 elements, steered by a click on the map](../images/lab/rf-arrays.png)

![The rotating radar tool](../images/lab/rf-radar.png)

## How far to trust it

- Arrays: every element has the same pattern, cos^q. Elements do not influence each other; real ones do, most of all when the
  beam is steered far to the side. Solve a panel in the **3-D field** mode when that matters.
- Dishes: the pattern comes from how the feed lights the reflector. Struts and what passes the edge are not in the side lobes.
- The part **array** sends its pattern as one cut across and one upwards. Beside these two cuts the side lobes are estimates.
- Radar: the radar equation with noise, echoes that glitter, and simple ground echoes. Rain, mirror images over water and
  the antenna's own shape as seen by others are not modelled.
- Wind on the dish is an estimate from its size, not a flow calculation.

The numbers are checked by the tests against known ones: beams and tapers, the disc of an evenly lit dish, the signal needed for a
chance of detection, the radar equation, false alarms, and speed and course of a target.

## If something is not right

| You see | Do this |
|---|---|
| The screen stays black | wire **uart:video** of the radar to **A**, and check that its antenna is on the same `beam` bus |
| Echoes but no tracks | **uart:tracks** of the tracker goes to **B**; a track needs three plots |
| Nothing is found | `tilt`: the beam may pass above or below. Is the target below the horizon, or closer than `nearest` (500 m)? |
| A target disappears now and then | its echo glitters, or it flies across the beam and is taken for something that stands still |
| A target at the wrong distance | it is farther than the pulse rate allows: `prf` 1500 gives 100 km |
| The dish on the motor lags behind | too fast or too much wind: the motor lost steps, see `lost` |
