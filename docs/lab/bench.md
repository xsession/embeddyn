# Bench

Measure and test the real board, and put the measurement beside the emulated run.

| | |
|---|---|
| **Open it** | the **Bench** button of the activity bar (no keyboard shortcut) |
| **Needs** | the `externals/pyontrust` submodule (`git submodule update --init --depth 1 externals/pyontrust`) and its Python packages (`pip install -e '.[bench]'`). It starts with Flask and NumPy. Real instruments need their makers' drivers |
| **Works on** | profiles, benches, diagrams and results in `bench` of embeddyn's data folder (`EMBEDDYN_BENCH_DIR`). **To Runs…** writes into the run history of the open project |

This tab is a frame around another program: the test bench, [pyontrust](../tools/pyontrust.md). The Lab starts it
as a child process and stops it when the Lab stops. Its pages (test profiles, instruments, CAN bus, oscilloscope
and more) are described on the tool page. This page is about what the Lab adds: it takes a measurement of the real
board and makes it a run of your project.

The idea is simple. The emulated board says what *should* happen. The bench says what *does* happen. Here you put
the two side by side.

## When to use it

- The firmware is on the real board. Does the board draw the current the emulation said it would?
- You have a CSV from an oscilloscope or a logger and want to compare it with a run.
- You need a test with limits and a verdict, PASS or not, for a board.

## Your first five minutes

You need no instrument for this. The example project is `examples/mechatronics/dc-motor.yaml`.

1. Start the Lab on it, `embeddyn lab examples/mechatronics/dc-motor.yaml`, and run it once, so there is an
   emulated run to compare with.
2. Click **Bench**. The pill says `running`. If it says `stopped`, press **▶ Start**. With `setup needed` or
   `not found`, the **Setup** group on the left says what to fetch or install.
3. The frame opens on the bench's HIL Dashboard. That page touches no hardware. Run the example profile
   `sleep_current` there: it uses a simulated meter.
4. The result appears on the left under **Measurements**, with its date, its length and the word `simulated`.
   Press **To Runs…** beside it.
5. A dialog lists the measured columns. Give each one the name of the project's signal it is to be compared with,
   for example `electrical.motor_current`. An empty name leaves a column out. The value is multiplied by the
   **Factor**, so 1000 makes mA of A. Press **Put into Runs**.
6. The Lab shows the **Runs** tab of the dock. The measurement is in the list beside the emulated run. Click it to
   compare the two.

A simulated current is not your motor's current, of course. The steps are the same with a real meter.

To bring in a file from another instrument, press **From a CSV file…**. The time must be in the first column.
Comma, semicolon or tab, and decimal commas, are understood.

## What is on the screen

| Control | What it does |
|---|---|
| **Measurements** | the bench's results, the newest first, each with its verdict when the test had limits |
| **To Runs…** | puts that measurement into the run history of the open project |
| **From a CSV file…** | does the same for a CSV from an oscilloscope, a logger or the plotter |
| **Setup** | the Source, the Python, the Results folder and the Modules that are missing or optional |
| **Check again** | looks for pyontrust and its Python packages again |
| **▶ Start**, **■ Stop** | start and stop the test bench. Stop cuts off a test that runs |
| **⟳**, **⧉ Window** | reload its page, or open it in a browser window of its own |

In the dialog of **To Runs…**: one row per measured column with **Signal of the project**, **Factor** and
**Unit**, and the time of the measurement at which the run starts.

## How it connects to the rest

- **To Runs.** A measurement in **Runs** is compared with an emulated run like any two runs: each signal overlaid,
  with the largest difference. Open a project first; without one there is nothing to compare with. The Runs tab is
  in the dock of [Design](design.md).
- **After the probe.** Flash the board in [Debug probe](probe.md), then measure it here.
- **Results that are not real say so.** A result made with a simulated instrument is marked `simulated` in the
  list and in the dialog. A test that broke off shows `error`, never a pass.
- **Without the GUI.** `GET /api/bench`, `POST /api/bench/start`, `POST /api/bench/stop` and
  `POST /api/bench/measured`.

!!! warning "It switches real things"
    The bench can run commands and switch power supplies, and it has no login. Only the Lab's own page may show it
    in a frame.

## Go deeper

- [Bench workspace](../reference/lab.md#bench-workspace) in the Lab reference.
- [Test bench (pyontrust)](../tools/pyontrust.md): its pages, a test profile, the variables, the API and the
  [known limits](../tools/pyontrust.md#known-limits).
- [Run history](../reference/lab.md#run-history): how two runs are compared.
- Tutorial: [Estimating parameters from a bench test](../tutorials/estimation.md).
