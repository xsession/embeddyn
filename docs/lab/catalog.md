# Catalog

Look up a component (a sensor, display, actuator, dev board, FPGA or microcontroller) and send it to the tool that uses it.

| | |
|---|---|
| **Open it** | the list button of the activity bar, or **Alt+6** |
| **Needs** | nothing. The catalog comes with embeddyn and works without a network |
| **Works on** | the component catalog in the Studio data folder. **Import library** adds a `.json` or `.csv` library of your own |

![The component catalog](../images/lab-catalog.png)

## When to use it

- You want to know if embeddyn has a model for a chip, and how good the model is (its **tier**).
- You look for parts by what they are: every I2C sensor, every display, every dev board.
- You want a starting point for a part of your own, with the right interface pins.
- You want to open a microcontroller or FPGA in the tool that programs it.

## Your first five minutes

1. Press **Alt+6**. The table lists the components (the first 1000; search or filter for the others), and the size
   of the whole catalog is in the status bar.
2. Type a part name or a vendor in the search field, for example `tmp102`. The table narrows as you type.
3. Clear the search. Set **Kind** to `sensor` and **Bus** to `i2c`: now you see every I2C sensor.
4. Click a part. The panel on the right shows its picture, its box with the pins, its ID, kind, bus, tier and Renode class.
5. Press **Build a part from it…** (or double-click the row). The [Builder](builder.md) opens with a new part whose
   interface pins follow the component's bus. Give it equations there and save it.
6. Go back and set **Kind** to `devboard`. Click a board: its 3-D shape turns in the panel. **Add to the 3-D view**
   puts it in the open project as a body; a board the Lab can emulate also has **Add the dev board**.

## What is on the screen

| Control | What it does |
|---|---|
| Search field | finds by model, vendor, ID or Renode class |
| **Kind** | display, sensor, actuator, devboard, fpga and more |
| **Bus** | usb, i2c, spi, uart, analog, gpio … |
| **Model tier** | how deep the model goes: driver compatible, profiled behavioral, Lab dev board (boots firmware) … |
| **Import library** | reads a component library (`.json` or `.csv`) into the catalog |
| **Cards**, **Details**, **Large icons** | small pictures with two lines, a table with all columns, or large pictures |
| The parts | click to select, double-click to build a part |
| Detail panel | the selected component's data and its buttons |
| **Build a part from it…** | opens the Builder with the component as a start |
| **Add to the 3-D view**, **Webots PROTO**, **Add the dev board** | for parts with a 3-D shape (the Arduino bench) |
| **Open in OpenOCD Studio**, **Open in FPGA loader** | for programming targets: opens the chip in its tool |

## Finding a part, with pictures

The three lists work together with the search field. Here the kind `sensor`, the bus `i2c` and a word leave a
handful of parts out of more than two thousand:

![Searching the catalog and choosing a part](../images/lab/catalog-find.gif)

The panel on the right belongs to the selected row:

![An I2C temperature sensor with its 3-D shape and its data](../images/lab/catalog-sensor.png)

- The **picture** turns with the mouse. The words under it say what it is: the part's **own shape** in its real size
  (`size_mm`), a **module** that carries the chip, or, drawn pale, only the **usual package** of such a chip.
- **How it connects** is the box it gets on the schematic. When the pins of a part are not known, they are those of its bus.
- **Tier** tells how much of the part is modelled. `lab_devboard` boots firmware in Renode. `driver_compatible`
  has a model written against the part's real driver. `shape_only` is a body with pins for the 3-D view and has no
  behaviour in a run. The [reference](../reference/lab.md#arduino-bench) counts them.
- **Renode class** is the peripheral you name in a `.repl` platform file. An empty field means that no Renode
  model stands behind the part.
- **pins** is what the part offers to the [breadboard and the board editor](design.md).

If the part you need is `shape_only`, press **Build a part from it…** and give it equations, or
[write a model for Renode](../services/renode/new-peripheral-tutorial.md).

## How it connects to the rest

- [Builder](builder.md) turns a component into a Lab part with equations.
- [Design](design.md) gets dev boards and 3-D bodies from here; they also stand in its parts library.
- [Debug probe](probe.md) and [FPGA loader](loader.md) open a programming target with the right configuration.
- [Settings](settings.md) has **Downloads**: the catalog as `.csv` and the Renode component models as `.zip`.
- On the command line: `embeddyn studio catalog STM32 --bus SPI --limit 50`.
- The number of components is in the status bar of every workspace.

## Go deeper

- Reference: the [workspaces table](../reference/lab.md#workspaces) (what the catalog holds) and the
  [Arduino bench](../reference/lab.md#arduino-bench) (the parts with 3-D shapes).
- [Local Studio user guide: component catalog](../user/STUDIO.md#component-catalog).
- [Projects and data](../user/PROJECTS_AND_DATA.md): the larger `embeddyn library` commands.
- [Sensor chips](../reference/sensor-chips.md) and [popular parts](../reference/popular-parts.md): what is modelled.
