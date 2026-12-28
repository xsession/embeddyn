# Power

See where, when and for what a machine needs power: a tree of the machine, its subsystems, its parts and their loads, over
the time of a run.

| | |
|---|---|
| **Open it** | the button with the lightning in the **RUN** group of the activity bar |
| **Needs** | a run of a project. Mechanisms, motors, heaters, batteries and emulated processors are found by themselves |
| **Works on** | the run that is going on, and every run that is kept, also those from before this tab existed |

![The Power tab with a robot cat that begins to trot](../images/lab-power.png)

## Your first five minutes

1. Open a machine, for example **Add component › System › Robot cat**, and the **Power** tab.
2. Press **Run**. The tree fills while the run goes on.
3. Read a row from left to right: **what** it is, its **average** and **peak**, **when** the peak was, its **energy** and
   its **share** of the whole. The strip at the right says when it took power: the brighter (in the light theme: darker),
   the more.
4. Point at the curve above the strips. The first column of numbers now shows every row at that moment. Click to hold it.
5. Drag over the curve to zoom. All numbers are then those of the time that you see. **Whole run**, or a double click,
   goes back.

![One second of the trot: the knees of the legs across take power together](../images/lab-power-steps.png)

**Battery** takes the energy of a battery in Wh and shows how long it lasts at the average that you see. **Find a part**
narrows the tree. A click on a heading sorts it. **Save CSV** writes the tree and all curves into a file.

## Reading the tree

![A DC motor on an H-bridge: 262 W on average, almost all in the electrical part](../images/lab/power-motor.png)

The boxes at the top are for the part of the run you see: average, peak with its moment, energy, and the row that
needs the most. The tree below begins with the whole machine; open a row to see what is in it. A line at the right,
under the curve, says how many rows are only estimates, so you know which numbers to check first.

## Where the numbers come from

Choose a row to read, in the panel at the right, how it was worked out. Each load has one of these signs:

| Sign | Where it comes from |
|---|---|
| **measured** | a pin of the run in watts, or volts times amperes of one part |
| **calculated** | the work of a drive, force times speed, divided by the efficiency of its motor and driver (75 % if nobody says otherwise), or what a cut takes at the tool, divided by that of the spindle (80 %) |
| **estimate** | a processor by its family, awake at full speed; a fan, pump, relay or lamp by a usual rating, for as long as the firmware has it on; a laser by its light, at 10 % |
| **by hand** | a load that you added |

An estimate is a starting value, not a measurement. Put in the number from the data sheet or from your own multimeter.

Some pins in watts are not taken from the supply: the heat in a winding is a part of what its motor took, and the total of
a mechanism is the sum of its drives. They are left out of the sums, so that nothing is counted twice. **Also what is not
counted** shows them.

## Change how a load is worked out

In the panel at the right:

- **Counted in the sums**: on or off.
- **Efficiency**: of motor and driver together.
- **At rest**: watts that are taken all the time. A stepper motor or a servo that holds still does no work, so the
  mechanism says 0 W, but its current flows. Put that in here.
- **When it is on** or **Takes**: the rating of an estimate.

**＋ Load** adds something that is not in the model, such as a Wi-Fi module: all the time, or times a signal of the project.
All this is saved with the project and can be undone in Design. It holds for all runs of the project.

## A battery that is too small

With a battery in the model the tab also shows what the battery gave. If its voltage falls below 80 % of its usual value,
a line above the tree says when. The robot cat shows it: in the first 20 ms all its drives jump to their places with no
limit of current, and three cells cannot give that. Start the drives one after the other, limit them, or take a larger
battery.

## A row for each drive

The ready machines have a pin for the power of every drive. In a mechanism that you saved earlier there is one row, **all
drives**. To get one row for each: open it in the [mechanism editor](builder.md#the-mechanism-editor), choose a link, and
tick **Power out** under **Friction, stiffness, readings**.

## Without the window

```bash
embeddyn mechatronics power
```

prints the tree of the latest run. Give it the id of another run, `--from` and `--to` for a part of the time, or `--json`
for everything with the curves. It does not know the changes that you made in the panel. The AI assistant has the same as
the tool `power`, with your changes.

## What it does not know

- Losses that are in no model: wires, connectors, voltage regulators, the electronics of a board beside its processor.
- Sleep: an emulated processor is counted as awake all the time.
- Braking: a drive that is pushed is counted as if it had to work. No energy goes back into the battery.
- A drive in a model without a limit of current can show a peak that no real motor reaches.
