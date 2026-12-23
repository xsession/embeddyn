# Builder

Make a reusable schematic part from pins, parameters and a few equations, without writing a model by hand.

| | |
|---|---|
| **Open it** | the plus button of the activity bar, or **Alt+7** |
| **Needs** | nothing |
| **Works on** | `<id>.json` (the part's description) and `<id>.py` (the generated model) in your parts folder: `$EMBEDDYN_PARTS_DIR`, else `parts/` in the Studio data folder |

![The component builder](../images/lab-builder.png)

## When to use it

- The library has no part for your sensor, filter or load, and its behaviour fits in a few equations.
- You want to try an idea quickly: a first-order lag, a gain with an offset, a body that heats up.
- You want a part with the interface of a real component from the [Catalog](catalog.md).

The Builder makes *equation* parts. It does not run a firmware file: for that, use a dev board or **＋ Emulation…**
in [Design](design.md).

## Your first five minutes

1. Press **Alt+7**. On the left, under **Templates**, click **First-order lag**. The form fills in: an input pin,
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
