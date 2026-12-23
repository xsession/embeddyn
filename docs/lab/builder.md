# Builder: Add component

One window for getting a part onto the schematic: take a ready one from the library, or make your own. Every category
has an editor made for it.

| | |
|---|---|
| **Open it** | **＋ Add component…** above the parts list in [Design](design.md), or the plus button of the activity bar (**Alt+7**), where the same window fills the tab |
| **Needs** | nothing; circuits need ngspice, boards and emulations need Renode |
| **Works on** | your parts folder: `$EMBEDDYN_PARTS_DIR`, else `parts/` in the Studio data folder |

## Which editor

Choose by what you have in hand. The rail on the left says the same.

| You… | Editor | What it makes |
|---|---|---|
| have its circuit | **Electrical** | a circuit, **drawn** or as a **SPICE script**, run by ngspice |
| know what it weighs | **Mechanical** | inertias or masses on shafts, springs, dampers and gears |
| have its datasheet | **Actuator** | a servo, motor, stepper, linear actuator or solenoid |
| see something get warm | **Thermal** | bodies with a heat capacity, and the ways their heat takes |
| know what acts from outside | **Environment** | signals over the time: points to drag, sine, step, ramp, pulse, noise |
| know how it behaves | **Equation part** | inputs, parameters, states and outputs as equations |
| want a ready part with other values | **Your version** | this motor with that resistance, this board with that firmware |
| have a board, a screen, a firmware file | **Board**, **Display module**, **Emulation** | hardware that runs firmware, or belongs to it |
| set it by hand, watch it, see it move | **Source**, **Instrument**, **3-D body** | one of the Lab's own, set up, tried and named |
| let parts talk to each other | **Bus** | a named line or radio channel, with the parts that speak on it |
| only want to draw it | **Symbol only** | a box with pins; it is not simulated |

Going from one editor to another keeps what you began; a dot on the rail marks what is not saved. The steps at the top
(choose, describe, check, add) say how far you are.

## Change a part

| The part is… | Do this |
|---|---|
| in the library | choose it and press **✎ Change it into my own…** (your own parts: **✎ Change it…**). In Design, the **✎** beside a part in the list opens the library at it |
| on the schematic | select it and press **✎ Change…** in the panel on the right, or the right mouse button, **Change…**. **Apply to** *its name* changes the placed part; **Save** also keeps it in the library |

A ready part itself is never changed: you get one of your own. Motors, sensors, controllers and boards on a bus open in
**Your version**: grey is what the ready part has, and you write over what is different. A ready dev board opens as a
copy in the board editor, with its LEDs and buttons; **Only other firmware…** keeps the board and changes its program.
Instruments, sources and 3-D bodies open in their own editors.

When a part of your own is saved again, the ones made from it on the open schematic change with it: they take its new
pins, and keep their wires and the values set on them.

A few parts have no values here because a file says what they are: a Webots world, a MuJoCo model, an FMU, a CSV
record. Their file is chosen in the panel on the right.

## What the colours mean

- A **square** is the colour the part's box has on the schematic: purple firmware, orange electrical, blue mechanical,
  red thermal, green environment, as in the drawing's own legend.
- A **bar beside a heading** is what the fields are about, the same in every editor: what it is, how it connects, how
  it behaves, how it looks, is it right.

## The electrical editor

**Drawing:** click an element to put it on the sheet; click a pin, then another pin, to wire them (or drag from one to
the other). ++r++ turns, ++f++ mirrors, ++delete++ removes, ++ctrl+z++ undoes. Every circuit needs a **Ground**. The
**Input voltage**, **Input current** and **Output voltage** elements are the part's pins; an ammeter with a name is a
pin for its current.

**SPICE script:** write or paste a netlist, or press **Take it from the drawing**. Under **Pins of the part**, an input
*drives* a voltage or current source of the script, an output *reads* `V(node)`, `V(a,b)` or `i(Vsource)`. Leave out
`.tran` and `.end`. `.include` and `.control` are refused: a part must carry everything itself.

The **test run** switches the inputs on after a tenth of the time, so that a filter shows how it responds. In a project
with several circuits each one after the first runs in a process of its own.

## Your first thermal part

1. **Thermal**, **Chip on a heat sink**. Two bodies, a path between them, and one to the surroundings.
2. The test run shows both temperatures for 10 W. Double the resistance to the air: the end temperature rises.
3. Drag from a body's ○ to another body, or to the bar at the foot, for a further heat path.
4. **Add to the schematic** saves it under **My parts** and places it. Wire a power in W to `chip_heat`.

## The equation part

### When to use it

- The library has no part for your sensor, filter or load, and its behaviour fits in a few equations.
- You want to try an idea quickly: a first-order lag, a gain with an offset, a body that heats up.
- You want a part with the interface of a real component from the [Catalog](catalog.md).

The Builder makes *equation* parts. It does not run a firmware file: for that, use a dev board or **Emulation**
in [Design](design.md).

### Your first five minutes

1. Press **Alt+7** and choose **Equation part**. On the left, under **Templates**, click **First-order lag**. The form fills in: an input pin,
   an output pin, the parameters `tau` and `k`, one state and one output equation.
2. Read the **States** row: a state has a derivative, written as an expression, here `(k * u - x) / tau`. The Lab
   integrates it for you. The **Output equations** say how each output pin follows from pins, parameters and states.
3. Look right: **Symbol** shows the part as the schematic will draw it.
4. Press **▶ Test** (Ctrl+Enter). The part runs alone with its inputs held, and the plot shows its outputs. Change
   the parameter and test again: the curve rises faster or slower.
5. Give the part an **ID** and a **Name** of your own, then press **Save part** (Ctrl+S). It now stands under
   **My parts**, here and in the Design library.
6. Press **Add to the schematic**. The Lab saves the part, places it on the open project's sheet and shows it there.

## What is on the screen

| Area | What it does |
|---|---|
| **Parts** (left) | **New**, **Copy**, **Delete**; the lists **My parts** and **Templates**; the folder the parts are kept in |
| **Identity** | **ID** (the file name), **Name**, **Category** (where it stands in the library), **Domain**, **Icon**, **Description** |
| **Input pins**, **Output pins** | the pins, with units |
| **Parameters** | values you can change later in the inspector |
| **States** | variables with a derivative; integrated with RK4 |
| **Output equations** | one expression per output. The names and functions you may use are listed below the fields |
| **Import…**, **Export** | a part as its `.json` file |
| **▶ Test** | runs the part alone (Ctrl+Enter); **duration s** sets how long |
| **Save part** | writes the files and adds the part to the library (Ctrl+S) |
| **Add to the schematic** | saves it and places it in the open project |
| **Symbol**, **Test** (right) | the preview, the values of the test inputs and the plot |

Expressions are arithmetic over the pins, parameters, states and `t`, with `sin cos tan atan2 sqrt exp log abs min
max clamp sign step` and `a if cond else b`. Anything else is refused, with the reason below the equations.

## How it connects to the rest

- A saved part appears in the parts library of [Design](design.md) under its category and simulates with the
  python backend, also from the command line.
- A double-click on a component in the [Catalog](catalog.md) opens the Builder with it: the bus gives the pins.
- The parts folder is set in [Settings](settings.md) under Saving locations.
- A controller is better made in [Control](control.md), and a state machine in [States](states.md).

## Go deeper

- Reference: [Component builder](../reference/lab.md#component-builder).
- [Lecture 2: Python plants](../lectures/02-python-plants/index.md) and the guide
  [Write a Python plant](../guides/python-plant.md), for models that need more than equations.
- [A private library](../guides/private-library.md): share parts inside your company.
