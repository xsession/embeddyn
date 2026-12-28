# States

Draw the state machine of your product, test it, and watch the running firmware move through it.

| | |
|---|---|
| **Open it** | the **States** button of the activity bar (no keyboard shortcut) |
| **Needs** | the `externals/chsm` submodule (`CHSM_HOME` names another checkout). No build and no Start button: the editor runs in the Lab's own process and starts with the tab |
| **Works on** | drawings in `~/.local/share/embeddyn/states` (`EMBEDDYN_STATES_HOME`). **Open** and **Save As** also reach the examples, the private libraries, the folder the Lab was started in, the open project's folder and the home folder |

![The States workspace follows emulated firmware, with the heat map](../images/lab-states.png)

The editor in this tab is [CHSM](../tools/chsm.md), shown in a frame. Drawing, checks, simulation and the code
generators are CHSM's own and are described on its tool page. The Lab adds three things: the drawing can follow a
run of the Lab, it can send events into that run, and it can be a part of the schematic.

## When to use it

- The logic of your product is a set of modes (off, heating, door open) and you want to see it, not read it in C.
- You want to test the machine before any firmware exists.
- The firmware runs and you want to know which state it is in, and which transitions it never takes.

## Your first five minutes

The example is `examples/mechatronics/oven-states-l476.yaml`. It runs the same oven twice: as generated C on an
emulated STM32L476, and as the drawing `statecharts/oven.html`.

1. Build the firmware once: `make -C examples/mechatronics/statecharts/oven-l476`.
2. Start the Lab on the project: `embeddyn lab examples/mechatronics/oven-states-l476.yaml`.
3. Click **States**. The editor appears. Use its **Open** to open `oven.html` from the examples.
4. Go to the editor's tab **Simulate** and click on a transition to take it. Here you test the drawing alone.
   **Keep as a test** saves what you just did as a test in the drawing.
5. Run the project, then press **Follow the run**. The active state lights up, each transition is a moving dot,
   and a heat map shows where the firmware spends its time.

The tests of step 4 check the simulated machine, not the firmware. Step 5 is how you look at the firmware.

## What is on the screen

| Control | What it does |
|---|---|
| **Add to the schematic** | makes the drawing a part of the schematic: its signals and guards are inputs, its states and variables are outputs |
| **Follow the run** | shows where the firmware of the latest run is in this machine |
| **⧉ Window** | opens the editor in a browser window of its own |
| the frame | the CHSM editor, with its tabs such as **Code**, **Simulate** and **Live** |

The Lab adds two sources to the editor's **Live** tab:

| Source | What it needs |
|---|---|
| Run of this Lab: serial text | the program writes a line such as `@oven off TOAST toasting` for each event. C from CHSM does so with `-DOVEN_TRACE` |
| Run of this Lab: state variable in memory | only the name of the variable. Nothing changes in the program |

## Drawing, simulation and code, with pictures

The editor shows the machine twice: as a **Drawing** and as a **Linear** chart, a list with the transitions as
lines at the side. **Both** shows them together, and a selection in one is marked in the other.

![The toaster oven: the drawing, the linear chart and the variables](../images/lab/states-edit.png)

### Simulate

Press **Start** on the tab **Simulate**. The active states are orange, and only the transitions that can be taken
now stand out. Click such a transition, or an event under **Send an event**.

![Toast, open the door, close it, bake, stop](../images/lab/states-simulate.gif)

- **Variables** shows the values the functions have written.
- **What happened** lists each event, the functions that ran and the state reached, in the order of the generated
  code.
- The **heat** colours show how long each state was active; *Recent* forgets, *Average* does not.
- **Keep as a test** stores the sequence. It runs again after every change, and the tab says which ones fail.

### Code

![The oven as plain C](../images/lab/states-code.png)

**Simple** needs no library: you call `oven_dispatch()` with a signal. **CRF-based** makes an active object with
an event queue. **Write the files** puts them into the folder named beside the button.

### Follow the run

Here the same drawing follows the firmware on the emulated STM32L476. The states and transitions come from the
trace lines on its serial port:

![The oven firmware runs; the drawing shows its state, times and transitions](../images/lab-states.png)

The table gives the share of time, the visits and the mean stay of each state. **Transitions** counts each way
through the machine: one that stays at zero was never tested.

## How it connects to the rest

- **As a part.** **Add to the schematic** saves the drawing and places it in [Design](design.md) as a part that
  runs without firmware, beside the firmware or in its place. A signal is sent when its input rises above 0.5. The
  outputs are `state`, `in_<state>` for each state, and the variables that its C writes.
- **Into the run.** Switch on *A click on a transition sends its event to the system*, and a click writes the event
  to the UART of the running firmware.
- **As firmware.** The tab **Code** chooses the kind of machine in C: **Simple**, plain C without a library, or
  **CRF-based**, an active object with an event queue.
- **Saved test sequences** run again after every change of the drawing; **Show on the drawing** marks what they did
  not go through.

## Go deeper

- [States workspace](../reference/lab.md#states-workspace) in the Lab reference: the part's YAML and the API.
- [CHSM](../tools/chsm.md): the editor, its code generators and its use in a debug session.
- [Lecture 10: State machines, HMI and displays](../lectures/10-states-hmi/index.md).
