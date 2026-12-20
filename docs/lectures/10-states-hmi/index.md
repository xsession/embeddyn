# Lecture 10 — State machines, HMI and displays

The logic of a product, its operator panel and its screens: a CHSM drawing that runs as a part of the
co-simulation and as generated C on emulated firmware, requirements of the logic as checks, and the Lab's tools for
panels, displays and LED chains.

<video controls preload="metadata" width="100%" src="video/lecture-10.mp4">
  <track kind="subtitles" srclang="en" label="English" src="video/lecture-10.vtt" default>
</video>

**Slides:** [HTML](slides.html) (arrow keys, `N` shows the notes) · [PDF](slides.pdf) ·
[source](https://github.com/xsession/embeddyn/blob/main/docs/lectures/10-states-hmi/slides.md)

## You will learn

- how a **hierarchical state machine** states event logic: states in states, transitions, guards, entry and exit
  actions, and the C of its functions;
- how a CHSM **drawing runs as a part** of a co-simulation (`backend: python`), with its inputs, outputs and trace;
- how to turn requirements of the logic ("never heats with the door open") into **metrics and scenarios**;
- how the same drawing runs as **generated C** on an emulated STM32L476, and how the **States** workspace follows a
  run;
- the operator's side: the **UI** workspace, **display modules** with **LVGL** screens, and the **LEDs** workspace.

**Needs:** the Python package and the CHSM submodule (`git submodule update --init externals/chsm`). The example and
the homework need nothing else: the drawing runs without firmware. The firmware version of the oven
(`examples/mechatronics/oven-states-l476.yaml`) needs Renode and Arm GCC; the LVGL screens need an LVGL 9 source tree
of your own.

## Example: a toaster oven from a drawing

`examples/lectures/10-states-hmi/oven-hmi.yaml` — the oven drawing `examples/mechatronics/statecharts/oven.html`
(used by relative path) as a part, fed by the button script of the firmware example (`oven-l476/buttons.csv`: TOAST,
BAKE, the door opened while it bakes, BAKE, TOAST, the door, TOAST). Its heater output closes a 200 W element (a
coupling of 10 A into a 2 Ω `ThermalRC`, 2 J/K and 1 K/W, in the thermal domain). Two LEDs (heater, lamp), a gauge
(air temperature) and a scope are the panel.

```bash
embeddyn mechatronics run examples/lectures/10-states-hmi/oven-hmi.yaml -o oven.csv
embeddyn mechatronics verify examples/lectures/10-states-hmi/oven-hmi.yaml --check scenarios
embeddyn lab examples/lectures/10-states-hmi/oven-hmi.yaml          # then States → Follow the run
```

| Metric | Value |
|---|---|
| `heater.integral` (seconds the heater is on; 6 s planned) | 5.97 s |
| `beeps.max` (runs that time out) | 3 |
| `door_open.max` (heater while the door is open, 3.05–3.95 s) | 0 |
| `lamp_open.min` (lamp in the same window) | 1 |
| `temperature.max` | 183 °C |
| `energy.integral` (into the element) | 1194 J |
| run time (12 s simulated) | about 3 s |

The three runs that time out end one tick early (100 ticks of 10 ms give 0.99 s), so 6 s of heating read 5.97 s. The
scenario `button-script` checks all five rows above it. The project has no external tool, so the test of the lecture
series runs it as it is; `--mock` would replace the drawing (a firmware-domain instance) with the mock controller.

The same drawing, generated as C, on an emulated STM32L476 beside the drawing:

```bash
make -C examples/mechatronics/statecharts/oven-l476
embeddyn mechatronics run examples/mechatronics/oven-states-l476.yaml
```

In our run (12 s simulated in 10.5 s) every heater and lamp edge of the firmware fell on the same step as the
drawing's, and both heaters were on for 49.75 % of the time (`firmware_heats.mean`, `drawing_heats.mean`).

## Homework: the cook changes their mind

`examples/lectures/10-states-hmi/homework/` — a new requirement: TOAST pressed while the oven bakes switches it to
toasting for 1 s. The starter's drawing `oven-homework.html` (a copy of the lecture's) ignores TOAST while it bakes.
Add what is missing in the States workspace until `embeddyn mechatronics verify … --check scenarios` passes. The task
is in the folder's `README.md`; a solution for instructors is in `homework/solution/`.

## Read more

- [CHSM: state machines](../../tools/chsm.md) and the [States workspace](../../reference/lab.md#states-workspace)
- [Universal UI Designer](../../tools/ui-designer.md) and the [UI workspace](../../reference/lab.md#ui-workspace)
- [Display modules on the schematic](../../reference/lab.md#display-modules-on-the-schematic) and
  [Screens of displays (LVGL)](../../reference/lab.md#screens-of-displays-lvgl)
- [LEDs workspace](../../reference/lab.md#leds-workspace)
- [Tutorial 11: the Lab](../../tutorials/lab.md)
