# CHSM: state machines

!!! tip "Where to read what"
    This page says how **embeddyn uses** the tool. The tool's **own manual** (install, first steps, every screen,
    troubleshooting) comes from its repository: [start here](../services/chsm/getting-started.md). For the Lab tab that shows it, see
    [the tab's page](../lab/states.md).

**Submodule** `externals/chsm` · **Lab workspace** States · **Language** Python, JavaScript (no build step) ·
**Licence** see its `LICENSE`

CHSM draws hierarchical state machines, checks and simulates them, writes their code and shows where a running one is.
One machine has two views, side by side, and both can be edited: the **drawing**, and the **linear statechart**, an
outline in which each state is a rail and each transition an arrow at its side.

![The States workspace follows emulated firmware, with the heat map](../images/lab-states.png)

## What it does

| | |
|---|---|
| **Draw** | states in states, initial states, guards, entry and exit actions, internal events; undo, automatic layout; on a phone too |
| **Check** | states that are never reached, missing initial states, transitions without a signal, undeclared functions |
| **Simulate** | runs the C written in the drawing. **Click on a transition to take it**; what can be taken stands out |
| **Test** | a simulated run is kept as a test in the drawing and repeated after every change; the drawing shows which states and transitions the tests went through. `chsm test *.html --junit out.xml` for a build server |
| **Generate** | C as a simple machine or on the CRF library (the drawing says which), C++, C#, Rust, Java, Python, TypeScript, JavaScript, Verilog, VHDL; one Jinja template each |
| **Live** | the state, the movement and a heat map of a real or emulated system |
| **Exchange** | QModel files of QP/QM, both ways |

On the command line, from its folder: `python -m chsm edit oven.html`, `generate`, `run`, `check`, `test`, `convert`, `new`.

A machine can be tried before there is any firmware. Every button sends an event, and the drawing shows the way it takes:

![Sending events to the simulated machine](../images/lab/states-simulate.gif)

![The code of the same machine, live, in ten languages](../images/lab/states-code.png)

## In a debug session

`externals/chsm/vscode-debug` is a VS Code extension that follows the machine while you debug with cortex-debug: the
state after every step, while the program runs through Live Watch, or every event from the text of an emulated UART.

![cortex-debug on emulated firmware, with the state machine beside the code](../images/chsm-cortex-debug.png)

```json
"chsm.debug.machines": [{ "drawing": "oven.html", "variable": "oven", "trace": "localhost:3456" }]
```

For firmware in Renode use `trace`, with `emulation CreateServerSocketTerminal 3456 "term" false` and
`connector Connect sysbus.usart2 term` in the script: Renode's GDB server takes one client, so there is no Live Watch.
A click on a transition calls the paused program, or sends the event to it while it runs. Its
`vscode-debug/README.md` says how to install it.

## How embeddyn uses it

- The [States workspace](../reference/lab.md#states-workspace) serves the editor from the Lab's own process and adds two
  live sources: the text of a run, and a variable in the memory of an emulated microcontroller.
- A drawing is a part of a co-simulation: `model: statecharts/oven.html` with the `python` backend.
- Code: `embeddyn/mechatronics/statechart/`. Example: `examples/mechatronics/oven-states-l476.yaml`.
- The editor's **Open** and **Save As** reach the examples, the private libraries, the folder the Lab was started in,
  the open project's folder and the home folder.
- The **sensor machine** (`languages/c/modules/devices/sensor`, one state machine for 228 I2C and SPI sensor chips)
  is the driver half of embeddyn's [sensor chips](../reference/sensor-chips.md): each chip is checked against its
  Renode model on an emulated STM32L476. Its README says how chips are listed (`list_chips.py`). The 38 drivers of
  the last batch (ADCs, energy meters, fuel gauges, IMUs and others) were benched one by one; their integration in
  the tree is not finished, so they have not yet been benched together.

The C modules of the submodule (`languages/c/modules/`) that embeddyn firmware uses:

| Module | Folder | What it is |
|---|---|---|
| CANopen (CiA 301) | `protocols/canopen` | a node made of state machines: NMT, SDO server and client (expedited, segmented, block), heartbeat, EMCY, SYNC, PDOs, TIME, store and restore parameters, LSS slave and master, a CiA 302 master; a node can start by itself (`start_by_itself_b`); `tools/co_od.py` writes the object dictionary from an EDS file |
| I2C and SPI masters | `protocols/i2c_master`, `protocols/spi_master` | the bus machines the device modules run on |
| Device modules | `devices/adc`, `dac`, `display`, `rtc`, `memory`, `temperature`, `humidity` and others | chip drivers as state machines: ADS1115, LTC2471, DAC8565, SSD1306, DS3232M, FRAM, LM73, TMP468, HTS221, SHT30 among them |

Each module has its drawings in `doc/`. CANopen and the sensor machine have a README too; the CANopen one lists every service, its
objects and the EDS comments it reads. How the modules are built and tested is in [C modules](../services/chsm/c-modules.md), and the
library they run on in [The CRF library](../services/chsm/crf.md).
