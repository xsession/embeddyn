# Quieter fan

Shape the surface of a blower's blades and the walls of its chamber, simulate the noise of each shape, and let a search look for the
quietest one that cools as well.

| | |
|---|---|
| **Open it** | the button with the three blades in the **HW** group of the activity bar |
| **Needs** | SolidCraft's source, which comes with embeddyn, and a graphics card. The first time, **Build the fan model** takes some minutes |
| **Also** | `embeddyn mechatronics fan`, and the tool `fan` of the AI assistants |

![The Fan tab with a small blower and some of its variants](../images/lab-fan.png)

The picture shows how the tab looks. Its numbers come from an earlier version of the simulation and do not hold.

## Your first study

1. Press **New** and begin from one of the two blowers: a small one for thin laptops, or one with two outlets.
2. Press **Add single changes**. Each known way to make a fan quieter becomes a fan of its own.
3. Choose a fan at the left. The picture is a cut through it: move **Height** to see notches and ribs, or press **3-D**. The
   thin line is the original.
4. Change a measure at the right. Changing a fan that has a run makes a new fan, so results always belong to their shape.
5. Press **Queue for simulation** for the original and for the fans to compare, then **Simulate**.

A run of the larger blower takes about 50 minutes on a Tesla V100. The runs go on when the Lab is closed. **Stop** ends the run that is on;
finished ones stay.

### The steps in pictures

**New** asks for a name and the blower to begin with:

![A new study](../images/lab/fan-new.png)

The cut through the blower, with the list of fans at the left and the measures at the right:

![A cut through the original fan](../images/lab/fan-cut.png)

Choosing fans one after another in the 3-D view shows what each change does to the shape:

![Going through the single changes in 3-D](../images/lab/fan-shapes.gif)

**Search** lists what may be changed and between which limits:

![The limits of a search](../images/lab/fan-search.png)

## Let it search

Open **Search**, tick **Search for a quieter fan**, and press **Simulate**. The search

1. tries each change by itself,
2. fits all runs so far with a model that also knows what it does not know,
3. simulates the shape that promises most, and begins again at 2.

You choose what it may change and how far. Its fans are never larger than the original, their wheels stay in balance, and it leaves out details
that are too small for the simulation. **What each change does** shows what it has learned.

## What you can change

| Part | Changes | What this rests on |
|---|---|---|
| **Blade surface** | ribs with channels between them, notches in the outer edge, skew over the height | the ribs and notches are after features that Noctua describes for its axial fans; skew is an assumption |
| **Chamber walls** | dents or grooves in the scroll's wall, gap to the covers, shape of the scroll | dents after Noctua's axial frames; grooves were measured on an air conditioner's fan |
| **Tongue** | gap, radius, slant | known remedies, measured on larger centrifugal fans |
| **Wheel** | uneven spacing, angles, number of blades | uneven spacing was measured on other fans: it lowers the tone more than the overall level |
| **Openings** | stepped inlet | after Noctua's axial frames |

Hold the mouse over a measure to read what it rests on. None of these was measured on a laptop blower of this size, which is why
each one is simulated.

## How the answers are made

- **Equal flow is equal cooling.** A fan that is quieter because it moves less air has gained nothing. The fan laws carry each fan to the speed where it
  gives the original's flow, and the noise is compared there.
- **± is chance.** The flow is turbulent, so two halves of a record differ. A difference smaller than the ± means nothing yet.
- **Cells.** The flow is worked out on a grid. A detail needs two cells or more, else the form warns: a rib of 0.3 mm does not
  count with cells of 0.25 mm.

- **The grid still matters.** On the larger blower, cells of 0.2 mm gave 13 % more flow than cells of 0.25 mm. Fans are therefore
  compared on the same grid only, and the best ones are worth a second run on a finer one: see whether they keep their order.

!!! warning "Simulated, not measured"
    A small blower gave about half the flow that a maker states for a slightly larger one, so take the differences between fans, not the
    absolute numbers. The simulation has the air's noise only. The motor, its bearing and a case that hums along are not in it. The best shape of a study is
    the one to print and to measure, not the last word.

## Take it with you

| Button | What you get |
|---|---|
| **Export** | the fan as an STL file, and as a design that SolidCraft opens |
| **Report** | all finished runs as a page: tables, spectra, ranking |
| **Use in a laptop** | the fan in the `laptop.json` of a cooling system, whose firmware then controls it |

From a shell:

```bash
embeddyn mechatronics fan my-fan --new legion --search 20 --start
```

```bash
embeddyn mechatronics fan my-fan
```

Studies are folders in `~/.local/share/embeddyn/fans` (or `$EMBEDDYN_FANS_DIR`).
