---
lecture: 10
title: State machines, HMI and displays
subtitle: The logic of a product, its operator panel and its screens
intro: >
  Welcome to lecture ten of the series on mechatronics co-simulation with embeddyn. In this lecture you draw the
  logic of a toaster oven as a state machine, run the drawing itself in a co-simulation, check it against its
  firmware, and meet the tools for the operator's side: panels, displays and LED chains.
---
# The logic of a product

- Most product firmware is **reacting to events**: buttons, a door, a timer, a fault
- Written as nested `if`s it grows into flags nobody can follow
- A **hierarchical state machine** says it as states, transitions, guards and actions
- CHSM draws one, checks it, simulates it, writes its C, and shows where a running one is

Note: Most of the firmware in a product reacts to events: a button, a door, a timer running out, a fault. Written as
nested if statements, that logic grows into flags that nobody can follow. A hierarchical state machine says the same
as states and transitions, with guards and actions. CHSM, a submodule of embeddyn, draws such machines, checks them,
simulates them, generates their code and shows where a running one is.

---
# The oven as a drawing

![The States workspace follows emulated firmware, with the heat map](../../images/lab-states.png)

- `closed` holds `off` and `heating`; `heating` holds `toasting` (100 ticks) and `baking` (250 ticks)
- `DOOR_OPEN` leaves `closed` from **any** inner state: one arrow, not one per state
- `heating`: `entry/ heat(true)`, `exit/ heat(false)`, `TICK/ count()`

Note: Here is the toaster oven of the examples. The closed state holds off and heating, and heating holds toasting and
baking. One arrow, door open, leaves closed from any state inside it, which is what hierarchy buys: the heater goes
off however deep the machine was. Heating switches the heater on at entry and off at exit, and counts down on every
tick of ten milliseconds.

---
# Guards, actions and C

```text
TICK [done()]/ beep()          heating → off
entry/ set_time(100)           toasting
```

```c
set_time(uint16_t ticks)   self->left = ticks;
done()                     return self->left == 0;
count()                    if (self->left > 0) { self->left--; }
```

- The drawing carries the C of its functions and its variables (`left`, `heater`, `lamp`, `beeps`)
- `python -m chsm check oven.html` reports unreachable states, missing initials, undeclared functions

Note: A transition can carry a guard in brackets and an action after the slash. Heating goes back to off on a tick when
done returns true, and beeps. The drawing holds the C of these functions and the variables they use, so the simulator
runs the same code that the generator writes into the firmware. The check command reports unreachable states, missing
initial states and functions that nobody declared.

---
# The drawing as a part

```yaml
logic:
  domain: firmware
  model: ../../mechatronics/statecharts/oven.html
  options:
    backend: python
    parameters: {tick: TICK, period: 0.01}           # the signal TICK every 10 ms
    inputs: {TOAST: user.toast, BAKE: user.bake, DOOR_OPEN: user.door, DOOR_CLOSE: user.door_closed}
    outputs: {state: logic.state, heater: logic.heater, lamp: logic.lamp, beeps: logic.beeps,
              in_toasting: logic.in_toasting}
    events: {trace: logic.trace}                     # "@oven off TOAST toasting"
```

- Inputs: signals (sent when the input rises above 0.5), guards without C, variables its C does not write
- Outputs: `state`, `in_<state>` per state, the variables its C writes

Note: The drawing itself can be a part of the co-simulation, with no firmware at all. Name the HTML file as the model
with the Python backend. Its inputs are the machine's signals, sent when the input rises above one half, plus guards
that have no C. Its outputs are the state number, one flag per state, and the variables that its C writes. A trace
event names every transition.

---
# The lecture's project

```yaml
user:  {domain: environment, model: ../../mechatronics/statecharts/oven-l476/buttons.csv,
        options: {backend: replay, columns: {toast: user.toast, bake: user.bake, ...}}}
air:   {domain: thermal, model: embeddyn.mechatronics.plants:ThermalRC, ...}   # C dT/dt = P − (T − 25)/R_th
couplings:
  - {source: logic.heater, target: air.element_current, gain: "@element.amps"}  # 10 A in 2 Ω: 200 W
```

- A button script: TOAST, BAKE, the door opened while it bakes, BAKE, TOAST, the door, TOAST
- The heater warms the oven's air: 2 J/K, 1 K/W

Note: The lecture's project feeds the drawing from a script of button presses, the same one the firmware example uses.
It toasts, bakes, opens the door in the middle of a bake, bakes again, and toasts twice more. The heater output closes
a two hundred watt element, and a thermal model with a heat capacity and a thermal resistance turns that into the
temperature of the oven's air.

---
# Checks on a state machine

| Metric | Value |
|---|---|
| `heater.integral` (seconds of heating) | 5.97 s |
| `beeps.max` | 3 |
| `door_open.max` (heater, door open, 3.05–3.95 s) | 0 |
| `lamp_open.min` (lamp, same window) | 1 |
| `temperature.max` | 183 °C |
| `energy.integral` | 1194 J |

- Requirements become metrics on windows: "never heats with the door open" is a `max` of 0
- 6 s of heating reads 5.97 s: the three runs that time out end one 10 ms tick early (100 ticks: 0.99 s)

Note: Requirements of the logic become metrics. Six seconds of heating are expected: one second of toast, one of
baking until the door opens, a full bake and the rest. The run gives five point nine seven, because the three runs that
time out end one tick of ten milliseconds early. Those three end with a beep. And the safety requirement, never heat with the door
open, is the maximum of the heater output over the window when the door is open: zero.

---
# The same drawing as firmware

```bash
make -C examples/mechatronics/statecharts/oven-l476
embeddyn mechatronics run examples/mechatronics/oven-states-l476.yaml
```

- CHSM wrote C from the drawing; it runs on an emulated **STM32L476** in Renode, beside the drawing
- Same buttons for both: every heater and lamp edge of the firmware falls on the drawing's
- Heater on 49.75 % of the 12 s in both; the run took 10.5 s

Note: The same drawing, generated as C, runs on an emulated STM32 L4 in Renode. The firmware example runs it beside
the drawing, with the same button script. In our run every heater and lamp edge of the firmware fell on the same step
as the drawing's, and the heater was on for forty nine point seven five percent of the twelve seconds in both. The run
took about ten seconds. Agreement between the two is a test of the generated code.

---
# Following a run

- **States** workspace: **Follow the run** shows the active states, each transition as a moving dot, a heat map
- Sources: the run's serial text (`@oven off TOAST toasting`, C built with `-DOVEN_TRACE`), or a state variable
  read from the emulated memory after every step
- A click on a transition can send its event to the running system
- In VS Code: `externals/chsm/vscode-debug` follows the machine during a cortex-debug session

Note: The States workspace of the Lab follows a run. It lights the active states, moves a dot along each transition
taken, and paints a heat map of activity. It reads either the trace text that the firmware prints on its UART, or a
state variable straight from the emulated memory. A click on a transition can send that event into the running
system, and a VS Code extension does the same inside a debug session.

---
# The Lab

![The oven in the Lab: the drawing as a part, LEDs, gauge and scope](lab.png)

`embeddyn lab examples/lectures/10-states-hmi/oven-hmi.yaml`

Note: In the Lab the oven is three parts: the button script, the drawing and the thermal model. The heater and the
lamp each light an LED, the gauge shows the air temperature, and the scope shows the state number, the heater, the
door and the temperature. Run it, open the States workspace and press follow the run to watch the drawing move.

---
# Operator panels: the UI workspace

![The UI workspace with the designer's start page](../../images/lab-ui.png)

- **Universal UI Designer** (`externals/astro_ui_designer`): edits real sources, not a copy
- Web (Astro, React, Vue, Svelte, HTML), Qt Quick, Python GUIs, **LVGL** for embedded displays
- A simulation of the designed screens (F7), before anything is exported

Note: The operator's side of a product is a panel on a PC, a web page or a display on the device. The UI workspace
runs the Universal UI Designer, a visual editor that reads and writes the real source files: web frameworks, Qt Quick,
Python GUIs and LVGL screens for embedded displays. It can simulate the designed screens, with navigation and state,
before anything is exported.

---
# Displays and LVGL screens

![The GIGA Display Shield in the 3-D view, showing the firmware's frame](../../images/lab-display-glass.png)

- **＋ Add component…**, **Display module** makes a display module a part; **Put on a board…** wires it to a microcontroller
- **Design the screen (LVGL)…**: the canvas is the glass in pixels; **Save** writes `ui.c` / `ui.h`
- **Build & run on the board**: STM32F4 with ILI9341, ST7789, SSD1306, SH1106; LVGL is not shipped (`EMBEDDYN_LVGL`)

Note: A display is a part of a board. A display module made in the Lab is wired to a microcontroller's pins, and its
screen is designed in the UI workspace at the panel's real size. Saving writes the LVGL code. The Lab then draws the
screen with LVGL on this computer, builds the firmware for the board, runs it in Renode and shows what the emulated
display shows. LVGL itself is not shipped; you point the Lab at your own copy.

---
# LED chains: the LEDs workspace

![The LEDs workspace: an effect, its palette and the chain live](../../images/lab-leds.png)

- WS2812 and APA102 strips, rings and matrices of the project; 24 effects, 15 palettes
- Matrix wiring: data in, rows or columns, zigzag, panels in a chain
- The power the chain draws at 5 V, with a limit; **Export…** writes the show as firmware

Note: Status lights are often addressable LED chains. The LEDs workspace lights the chains of the project, strips,
rings and matrices, with effects and palettes. It knows how a matrix is wired, row by row or in zigzag, across several
panels. It estimates the current the chain draws at five volts and can limit it, and it exports the show as firmware,
or plays the frames the emulated firmware sent.

---
# Homework

**The cook changes their mind** — `examples/lectures/10-states-hmi/homework/`

- New requirement: **TOAST while baking** switches to toasting for 1 s
- The drawing `oven-homework.html` ignores TOAST while it bakes
- Add what is missing in the **States** workspace until `verify --check scenarios` passes

Note: Your homework is a new requirement for the oven. Someone presses bake, changes their mind and presses toast.
The oven must then toast for one second instead of finishing the bake. The starter's drawing ignores toast while it
bakes. Add what is missing in the States workspace, run verify, and explain why the heater does not flicker off and
on at the switch.

---
# Summary

- A **state machine** turns event logic into states, transitions, guards and actions
- A CHSM **drawing runs as a part**, and as generated C on emulated firmware; compare the two
- Requirements of the logic are **metrics on windows**: a `max` of 0, a count of beeps
- The operator's side: the **UI** designer, **display** modules with **LVGL** screens, the **LEDs** workspace
- Next: **Lecture 11 — FPGA and HDL co-emulation**

Note: To sum up: a state machine turns event logic into a drawing you can read. The same drawing runs as a part of the
co-simulation, and as generated C on emulated firmware, and the two can be compared. Requirements become metrics over
windows of time. The operator's side has its own tools: the UI designer, display modules with LVGL screens, and the
LEDs workspace. Next time: FPGAs and HDL in the loop.
