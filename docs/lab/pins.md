# Pins

Decide which signal is on which pin of a chip, with conflict checks, and generate the files the firmware needs.

| | |
|---|---|
| **Open it** | the chip-with-a-dot button of the activity bar, or **Alt+8** |
| **Needs** | the submodule `externals/pin_configurator` (`git submodule update --init externals/pin_configurator`) and the `pins` extra (`pip install -e '.[pins]'`) |
| **Works on** | pin plans (`.zpinproj`); for the open project `pins/<project>-<node>.zpinproj` beside the project file. The configurator writes devicetree overlays, `prj.conf` and firmware projects |

![The Pins workspace: the pin configurator in the Lab](../images/lab-pins.png)

This tab is an **embedded external tool**. The frame shows the pin configurator, a program of its own that the Lab
starts as a child process on this computer. What the Lab adds is the side panel on the left: it starts and stops the
tool, compares the schematic with the pin plan, and sets up a firmware folder for emulation.

## When to use it

- You start a board and must choose pins: which pin can be that UART, that timer channel, that ADC input?
- Two signals want the same pin and you want to see it before the board is made.
- The schematic and the firmware's pin plan have drifted apart and you want one list of the differences.
- You have a firmware folder and want Renode debug scripts and a `lab.yaml` for it.

## Your first five minutes

1. Press **Alt+8**. The configurator starts by itself; if its Python packages are not there yet, the Lab installs
   them first and the top line says *setting up…*. Only a missing Python is yours to install.
2. After a moment the configurator's page fills the frame (**▶ Start** starts it again after a **Stop**). **⧉ Window** opens it in a browser
   window of its own if you want more room.
3. In the configurator, choose a board package and assign pins; it checks for conflicts as you go. What the tool
   can do on its own is on its [tool page](../tools/pin-configurator.md).
4. Now the Lab's part. Open a project with a microcontroller, for example
   `examples/lectures/07-boards-pins/nucleo-blink.yaml`, and come back. The side panel lists the configurator's
   board packages that fit the project's dev boards, best first. Click one to copy its name for the configurator's
   board list.
5. Under **This project's chips** there is a card for every firmware node that has pin signals. Each signal shows
   its pin in the schematic and its pin in the plan. **Make a pin plan** writes the pins that are clear and opens
   the plan in the configurator.
6. Press **■ Stop** when you are done. The tool also stops with the Lab.

For a whole example, from an empty pin plan to a debug session, follow
[tutorial 13](../tutorials/mspm0c1104-pinout-debug.md).

## What is on the screen

| Control | What it does |
|---|---|
| **Check again** | looks for the configurator and its Python modules again |
| **▶ Start**, **■ Stop** | runs the configurator on a free localhost port, or ends it |
| **⟳**, **⧉ Window** | reloads its page; opens it in a browser window of its own |
| **The board builder's board** | the board the Lab's board builder works on |
| **This project's chips** | one card per chip: every signal with its pin in the schematic and in the plan |
| **keep in step** | for chips that are no board: a pin moved in the plan moves on the schematic, and a signal added on the schematic comes into the plan |
| **Firmware project: emulation setup** | **Board**, **Project folder**, **Firmware ELF**, **Pinout**; **Set up** writes debug scripts, VS Code tasks and `lab.yaml`; **Open lab.yaml** opens it in the Lab |
| **Setup** | where the configurator was found, the Python that runs it, missing modules |
| **Process output** | what the child process printed |
| The frame | the pin configurator itself |

In the configurator, a violet dot marks what is for Zephyr only. Everything without a dot also serves bare-metal,
Arduino and vendor projects.

## How it connects to the rest

- The chips and their signals come from the schematic in [Design](design.md). **use in schematic** in a card changes
  the firmware binding there.
- **Open lab.yaml** opens the set-up firmware project as a Lab project, ready to **▶ Run**.
- FPGA pins are planned in [HDL](hdl.md); state machines and display screens are in [States](states.md) and
  [UI](uidesign.md).
- A plan becomes bindings on the command line too (see lecture 7).

## Go deeper

- Reference: [Pins workspace](../reference/lab.md#pins-workspace) and
  [the schematic's pins and the pin plan](../reference/lab.md#the-schematics-pins-and-the-pin-plan).
- The tool itself: [Pin configurator](../tools/pin-configurator.md), and
  [how embeddyn uses it](../tools/pin-configurator.md#how-embeddyn-uses-it).
- [Tutorial 13: from pinout to debugger on the LP-MSPM0C1104](../tutorials/mspm0c1104-pinout-debug.md).
- [Lecture 7: boards, parts and pins](../lectures/07-boards-pins/index.md).
