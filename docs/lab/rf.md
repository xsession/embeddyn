# RF / EMC

Design an RF circuit and watch its S-parameters change as you tune it; then check an antenna's match and a spectrum against EMC limits.

| | |
|---|---|
| **Open it** | the antenna button of the activity bar, or **Alt+3** |
| **Needs** | the `rf` extra (NumPy, SciPy, scikit-rf). openEMS and NEC2 are optional; the pills at the top of **Antenna and EMC** say what is found |
| **Works on** | RF designs `<id>.rf.yaml` in your own folder (`$EMBEDDYN_RF_DIR`, else `rf/` in the Studio data folder); Touchstone files (`.s1p` … `.s4p`), waveform and spectrum CSV files as stored assets |

![The Design mode with the 1 GHz low-pass example: schematic, variables and goals at the left, curves and Smith chart below](../images/lab-rf-design.png)

<figure markdown="span">
![Press Optimise: the variables move and the missed goal turns green](../images/lab-rf-optimise.gif)
<figcaption>Press <strong>Optimise</strong>: the variables move until every goal is met.</figcaption>
</figure>

The other mode, **Antenna and EMC**:

![The Antenna and EMC mode of the workspace](../images/rf-emc-cockpit.png)

The workspace has three modes, chosen at the top left:

| Mode | What it is for |
|---|---|
| **Design** | draw an RF circuit, simulate, tune, synthesise filters and matching, amplifiers, layout, radio systems |
| **Antenna and EMC** | a measured or simulated S11, a patch antenna, and spectra against EMC limits |
| **3-D field** | the copper of a design, a patch antenna or a noise source inside a CAD design, solved in 3-D by [SolidCraft](mechanical.md) |

## When to use it

- You need a filter or a matching network and want real part values, not only a formula.
- You have an amplifier and ask: is it stable, how much gain, what noise figure, what must the matching do?
- You want to know how many boards out of a hundred meet the goals when parts have 5 % tolerance.
- You measured S11 of an antenna, or a spectrum on the bench, and want to hold it against a target or a limit line.

## Your first five minutes

Everything here uses a design that comes with embeddyn. Nothing has to be installed beyond the `rf` extra.

1. Press **Alt+3** and choose **Design**. Under **Design**, in the group **Examples**, pick
   **Low-pass filter, 1 GHz**. The circuit is drawn by itself from its list of parts. Below it, the tab
   **S-parameters** shows the magnitude curves and a Smith chart.
2. Look at the left side. **Variables** has three sliders: `Cend`, `Cmid`, `Lser`. Move one. The circuit is simulated
   again after every change, so the curves move with the slider.
3. Still on the left, **Goals** lists what the filter must do (for example S21 above −1.2 dB up to 0.9 GHz). Point
   at a goal: it says whether it is met and what the worst value is.
4. Press **Optimise**. The Lab changes the variables inside their limits until every goal is met, and tells you
   how many circuits it tried. **Undo** (Ctrl+Z) brings your values back.
5. Click a curve. The frequency mark moves there and the cards beside the plot show every S-parameter, and the
   impedance into each port, at that frequency.
6. Open the tab **Yield** and press **Run**. Some hundred circuits with random parts are built and held against
   the goals: you see how many are good.
7. Open **Layout and files**. Here the circuit goes out as **Touchstone** or **SPICE**, and its copper as a
   **KiCad footprint**, **DXF**, **Gerber** or **Drill file**.

An example cannot be overwritten: **Save** asks for a name and an id and writes a copy into your folder.
[Tutorial 14, an RF filter from specification to copper](../tutorials/rf-filter.md) goes through a whole design.

## What is on the screen

**Design mode**

| Area | What it does |
|---|---|
| Top bar | **Design** (yours and the examples), **New** (an empty design with two ports), **Save**, **Save as…**, **Delete** (yours only), **Undo**, **Redo** |
| Left side | the selected part's values; **Sweep** (From, To, Points, Logarithmic, Impedance); **Board** (εr, Height, Copper, Loss tangent, Roughness); **Variables** with sliders (**+ Variable**); **Goals** (**+ Goal**, **Optimise**); **Ports** (**+ Port**) |
| Sheet bar | **+ Add a part**, the quick buttons **L**, **C**, **R**, **TLIN**, **MLIN**, where the new part goes (in line, to ground, parallel …), **Lines to microstrip** |
| Drawing | click a part to select it; right-click for **Properties**, **Duplicate in parallel**, **Swap its ends**, **Turn off**, **Replace by a wire**, **Delete** (Del) |
| **S-parameters** | magnitude and Smith chart; **Compare with a file…** lays a measured file over the curves; for two ports also stability, gain and noise circles and **Match port 1…** / **Match port 2…** |
| **Synthesis** | tools that make a circuit for you: **Filter**, **Impedance matching**, **Line calculator**, **Dividers, couplers, pads**, **Quarter-wave transformer**. **Use as the design** takes the result |
| **Power and load pull** | for designs with diodes or transistors: **Power sweep, two tones**, **Load pull, source pull**, **Mixer** |
| **Yield** | **Yield** (random parts and boards against the goals) and **Sensitivity** (what moves when one value rises by 1 %) |
| **Layout and files** | the copper drawn, and the exports; **3-D field study…** takes the copper to the **3-D field** mode; **openEMS model** writes a field-simulation script |
| **Radio system** | **Cascade budget**, **Mixer spurs**, **Radio link**, **Radar**, **Modulated signal**, **Phased array** |

A value with **⇄** beside it can become a variable with a slider. The shipped examples are a 1 GHz low-pass filter, a
2.4 GHz low-noise amplifier, a 1 GHz power amplifier, a 2.4 GHz microstrip band-stop and a 2.4 GHz diode mixer.

**Antenna and EMC mode**

| Area | What it does |
|---|---|
| Status cards and the four steps | Construction → Match → Noise → Decision: what is still waiting for data |
| **Patch / PCB stack-up** | **Calculate seed** gives a starting patch geometry from εr and thickness; **Export openEMS model**; **Apply S11 length correction** |
| **S-parameter measurement / simulation** | **RF file** + **Store locally**, then **Analyze S11** against **Target (MHz)** and **Return loss target (dB)**: S11 plot and Smith chart |
| **Spectral risk** | **FFT asset** or **FFT session** (a telemetry channel of a session), **Measured spectrum** (a trace of an analyzer), **Limit line**, **Correction (dB)**, **Custom limit mask JSON** |

**3-D field mode**

| Area | What it does |
|---|---|
| **Make a study from** | **The copper of the RF design** (microstrip lines, stubs and vias; each strip becomes a body, with a port at each end), **A patch antenna**, or **A noise source in a CAD design** (a port between two points of a design that is there already) |
| **Design and study** | pick a CAD design and one of its antenna studies; **Run the field solver**, **Stop**, **Show in Mechanical** |
| Curves | S11 and S21 of the field solver; dashed, the circuit model's answer when the study was made from the open design |
| **Result** | best match, gain, directivity, efficiency, heat; **Save Touchstone**, **Compare in Design** |
| **Emission of a signal** | the field strength of a clock (swing, rise time, duty) or of a constant level at the study's distance, against the FCC class A or B limit. The verdict says which frequencies the limit line covers |
| **Heat of the losses** | the heat in each body for the power sent in, and an estimate of the mean temperature in still air; **Use … °C in the RF design** writes it to the design's **Temperature** (noise, transistors and copper loss follow it); **Add an airflow study** gives the heat to a flow study in SolidCraft |

The study is saved in the SolidCraft design with its runs, so the same study can be opened, changed and run in
SolidCraft's Multiphysics workspace. It needs SolidCraft's command line and its field solver; the page shows the two
build commands when they are missing.

A spectrum from a simulation or a bench is a pre-check. It does not replace a measurement at a test house.

## How it connects to the rest

- **FFT session** reads a channel of a session started in [Emulation](emulation.md) and plotted in the
  [Monitor](monitor.md).
- The noise-source hints come from the project open in [Design](design.md).
- A footprint or Gerber from **Layout and files** goes into your PCB tool; the **openEMS model** comes back as a
  Touchstone file for **Compare with a file…**.
- On the command line: `embeddyn rf status` and the other `embeddyn rf` commands.

## What it does not do

The Design mode covers the daily work of a microwave circuit tool, not all of it. Left out:

- Junctions, steps, bends and the coupling between neighbouring lines are not in the circuit model. A 3-D field study
  includes them. It takes no lumped parts or transistors.
- Transistor models are simplified, and there are no foundry kits or vendor part libraries.
- No circuit envelope or Volterra analysis, no antenna synthesis, no layout-versus-schematic check, no ODB++ or
  IPC-2581 files. Radio systems are budgets, not standard-conforming signal libraries.
- The automatic layout does not close loops.

A run ends when the field has died away. A line takes seconds; the band-stop example, whose stubs ring, took about six
minutes, and a closed metal box with a clock inside about two to four.

Limits of the 3-D field study: curved and slanted metal becomes steps; copper thinner than a cell is a sheet without
thickness; board loss is set at the middle of the band; emission is for free space, with 6 dB added for the floor when
you ask for it. An emission result is an estimate, not a compliance test: cables, which often radiate most, count only
when they are bodies of the design.

## Go deeper

- [Tutorial 14: an RF filter from specification to copper](../tutorials/rf-filter.md).
- Reference: [limit lines and measured spectra](../reference/lab.md#limit-lines-and-measured-spectra).
- [RF / EMC user workflow](../user/RF_EMC.md): the antenna tuning loop, step by step.
- [RF / EMC simulation perspective](../RF_EMC_PERSPECTIVE.md): the solvers (openEMS, scikit-rf, NEC2) and the limits
  of accuracy.
- The example designs are in `embeddyn/rf/design/examples/` (`*.rf.yaml`): open one in a text editor to see the format.
