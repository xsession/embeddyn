# Mechanical watch

Design the movement of a mechanical watch, see it run, and measure it as a watchmaker does: rate, amplitude, beat error and power reserve.
See which part is too weak before you make it.
Or let the Lab listen to a real watch.

| | |
|---|---|
| **Open it** | the **Watch** button in the **HW** group of the activity bar |
| **Needs** | the module *Mechanical watch* of [Settings](settings.md); no other program. Only **Strength** needs SolidCraft's solvers, which the Lab builds itself |
| **Writes** | STL, STEP, DXF, SVG, a parts list, the sound of the watch |
| **Also** | `embeddyn mechatronics watch`, and the tool `watch` of the [MCP server](../guides/agent-kit-lab.md) |

![A movement with its bridges, train, lever escapement and balance](../images/lab/watch.png)

## Your first watch

1. The tab opens with a watch that runs. Press **Run**. Choose **Escapement** above the picture and **1/50** below it: the lever lets one tooth go at each beat.
2. Press **Timing** and change **Position** at the left to *Crown down*: amplitude and rate change as in a real watch.
3. Press **Find a train…**, say the beat and the power reserve, and click a result. The balance is fitted to the power, and all parts are arranged anew.
4. Press **Power**: amplitude and rate from fully wound until the watch stops.
5. Press **Strength**: the weakest part comes first, coloured by its stress.
6. Press **Export…** and choose a scale. Ten times as large can be printed.

**Undo** brings back what was there before. Three examples are in the list at the top; your own watches are below them.

## What can be set

| Group | What is in it |
|---|---|
| **State of the watch** | how far it is wound, position, temperature, and faults: uneven beat, unbalance, a hairspring that sticks, old oil |
| **Train**, **Sizes of the teeth** | teeth and modules from the barrel to the escape wheel |
| **Mainspring** | width, thickness, length, arbor, barrel, material |
| **Escapement** | lift, lock and drop, the shape of the teeth and the stones, the fork |
| **Balance**, **Hairspring and regulator** | sizes and materials, the pins of the regulator. The length of the hairspring is worked out unless you give it |
| **Losses** | oil, air, pivots |
| **Strength and knocks** | how hard the knock is, whether the jewels of the balance stand in springs, the rounding at the pivots |
| **Hands**, **Where the parts stand** | the wheels that drive the hour hand; the directions from one wheel to the next, and the size of the plate |

| Button | What it does |
|---|---|
| **Find a train…** | looks for whole teeth for a beat and a power reserve |
| **Fit to the power** | changes the rim of the balance and the hairspring, so that the amplitude is 300° lying flat and fully wound |
| **Regulate** | moves the regulator until the mean of the six positions is right |
| **Arrange** | finds directions with which nothing touches and the watch is small |
| **As new** | takes all faults away |

If something cannot work, a bar says why and **Show the setting** leads to it. The picture keeps the last watch that works.

## Look

Turn with the left button, move with the right one, zoom with the wheel; a click chooses a part. The layers are buttons above the picture, and
**Apart** pulls them from each other. The speed goes from 1/200 to one hour in a second. At high speed the mainspring runs down: the
amplitude falls, the watch goes wrong, and in the end it stops. The line below says how far it is off.

| Key | |
|---|---|
| **Space** | run and pause |
| **F** | the whole watch in the picture |
| **Ctrl+Z**, **Ctrl+Shift+Z** | undo, redo |
| **Ctrl+S** | save |

## Is it strong enough?

**Strength** works out the stress in 27 places: teeth and leaves, the flanks where they touch, arms, lever, arbors and pivots, both springs, and the
balance with its cock in a knock. Click a part to see it coloured by its stress and bent much more than it really is. Move the mouse over it to
read the stress there.

![The list of parts and the stress in a tooth of the barrel](../images/lab/watch-strength.png)

| Mark | Safety | It means |
|---|---|---|
| ✓ | 1.5 or more | strong enough |
| ! | 1 to 1.5 | close to its limit |
| ✕ | under 1 | too weak |

Safety 2 means that the part bears twice its load. For the mainspring the marks change at 0.95 and 0.75: it is worked to its limit in every watch.

| The load | |
|---|---|
| **Train and lever** | the mainspring fully wound, with the loss of each wheel; one tooth carries the whole force |
| **Hairspring** | the balance at its largest swing, as a spring that really bends far |
| **Mainspring** | its second coil, from wound to run down. It sets at the first winding, as real ones do |
| **A knock** | the weight of the balance times **Knock**, sideways and flat. 3000 g is about a fall of 1 m on wood |

Parts that are loaded again and again are judged for 20 years of running: a tooth of the barrel gets about 1,300 loads a year, the hairspring 126 million.

**If a part is too weak:** **Show the setting** leads to what changes it. For teeth and leaves that is the module of the pair, for the balance more arms or a
lighter rim. Press **Arrange** after a change of teeth and **Fit to the power** after a change of the balance or the mainspring.

The first time, the Lab builds SolidCraft's solvers in the background. That takes some minutes and needs [Rust](https://rustup.rs).

| Worked out | An estimate |
|---|---|
| the stress from shape and load, with SolidCraft's solvers; they are tested against formulas, the hairspring also against an exact solution | what the metals bear: usual values of watch materials, no data sheet |
| forces, from the torque of the mainspring | how hard a knock is, and the force at which a sprung jewel gives way |
| how the shape of a tooth's foot raises the stress | the rounding there: 0.15 of the module |

Wear, burrs, hardening faults and the winding parts are left out.

## Listen to a real watch

1. Lay the watch on the microphone of a phone in a quiet room and record half a minute.
2. Save the recording as a **WAV** file. MP3 and M4A cannot be read.
3. Press **Timing**, enter the **lift angle** of the movement (52° is common, its data sheet says it), and press **Open a recording…**.

You get rate, beat error, amplitude, and the strip that a timing machine draws. The recording stays on this computer. The clock of a phone or a
sound card is off by 1 to 4 seconds a day itself: for the last seconds, compare with a radio clock. A wrong lift angle makes only the amplitude wrong.
This was tested with simulated recordings, not with a real watch yet.

## Files

| File | What is in it |
|---|---|
| **STL** | each part flat on the plate, as a ZIP; equal parts once with their number in the name |
| **STEP** | solids at their real places. Curves are made of short flat faces |
| **DXF, SVG** | the widest section of each part from above, for etching, wire cutting or a laser |
| **Parts list** | all parts with number, material and size, and the sizes of the two springs |
| **Sound** | half a minute of ticking as WAV |

Springs are not in the body files: they are bought by their sizes.

## How exact is it?

| Worked out from the shapes and the laws of motion | An estimate that you can change |
|---|---|
| teeth, speeds, the hours that the hands show | the share of energy that the escapement loses (35 %) |
| how far the wheel turns at each beat: lock, recoil, impulse, drop | the quality of the balance in air (320) |
| amplitude, and what lever, unbalance, regulator pins and warmth do to the rate | the loss of each wheel and the friction of the pivots |
| | the torque of the mainspring, which falls evenly here and not in a real one |

- Amplitude and rate come from averages over one swing. Tests compare them with the motion worked out step by step: they agree within 0.3 s/day and 0.3°.
- So trust **how** a change acts more than the last second. Only a measurement tells how a watch that was built goes.
- Left out of rate and amplitude: the hairspring that breathes to one side, shocks, magnetism, and wear. **Strength** says how hard the hairspring pushes its pivots sideways.
- There is no winding crown, no automatic winding and no date: the watch is wound with a key on the square of the barrel arbor, and the hands have no setting work.
- Parts are built of flat layers. They show a movement that fits together, not finished drawings for a workshop: tolerances, rounded pivots and finishing are missing.
- The examples were made for this program. They are no copies of a maker's movement.

## By command

```bash
embeddyn mechatronics watch                                                       # the examples and your watches
embeddyn mechatronics watch --find 28800 --reserve 60 -o mine.watch.json          # a train for a beat and a power reserve
embeddyn mechatronics watch mine.watch.json                                       # its numbers
embeddyn mechatronics watch mine.watch.json --scale 10 -o model.zip               # its files: .zip, .step, .dxf, .svg, .csv, .wav
embeddyn mechatronics watch mine.watch.json --strength                            # its parts, the weakest first
embeddyn mechatronics watch --listen recording.wav --lift 52                      # measure a real one
```

Watches are saved as `<name>.watch.json` in `~/.local/share/embeddyn/watches`, or in the folder that `EMBEDDYN_WATCH_DIR` names.
